import asyncio
from http import HTTPStatus
from typing import Any

from httpx import HTTPStatusError, RequestError
from loguru import logger
from port_ocean.core.probe import ProbeCheck, ProbeCheckStatus, ProbeContext

from gitlab.clients.client_factory import create_gitlab_client
from gitlab.clients.gitlab_client import GitLabClient
from gitlab.probe.permissions import (
    GROUP_ACCESS,
    GROUP_ISSUES,
    GROUP_MEMBERS,
    GROUP_MERGE_REQUESTS,
    GROUP_PERMISSIONS,
    GROUP_RESOURCES,
    GROUP_SCOPE_KEY,
    PROJECT_FEATURE_FIELDS,
    PROJECT_FEATURES,
    READ_API,
    REPORTER_ACCESS_LEVEL,
    GitLabKindPermissionVerdict,
    accepted_scopes,
    authentication_failure_message,
    authentication_unreachable_message,
    connection_unverified_message,
    feature_disabled_message,
    feature_unreported_message,
    host_not_found_message,
    missing_configuration_message,
    no_group_membership_message,
    nothing_to_verify_message,
    no_reporter_projects_message,
    scope_denied_message,
    unexpected_status_message,
    unreachable_message,
)

# What a group's checks learned: the permissions it confirmed or denied, and the
# reason for each one it couldn't verify.
Outcome = tuple[dict[str, bool], dict[str, str]]

_MAX_CONCURRENT_GROUPS = 5


class AuthenticationFailedError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _top_level_groups(groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The groups whose parent isn't among the token's groups, the same notion the
    exporter uses (``get_parent_groups``). A token that is a member of a group and of
    its subgroups is probed once, through the group; a token that is a member of a
    subgroup only is probed through that subgroup. Groups pending deletion are left
    out, as the exporter does."""
    active = [group for group in groups if not group.get("marked_for_deletion_on")]
    ids = {group["id"] for group in active}
    return [
        group
        for group in active
        if group.get("parent_id") is None or group["parent_id"] not in ids
    ]


class GitLabPermissionProbe:
    """Verifies the GitLab token and what it can read in each of its groups.

    A group is GitLab's counterpart of a GitHub organization, so every check is scoped
    by ``group``. GitLab can't be asked what a token may do per kind, so the
    permissions each kind declares (``probe_permissions``) are derived from real
    calls, none retried, and only the calls the selected kinds need are made:

    1. ``GET /groups`` lists the groups the token is a member of. It is the
       authentication check: a rejected token, a wrong host, a rate limit, a server
       error or an unreachable GitLab fails the whole probe, and so does a 403, which
       means the ``read_api`` (or ``api``) scope is missing. It also confirms the
       ``read_api`` scope and the ``group`` kind for every group it returns. A token
       that belongs to no group (a project access token, or a user with only personal
       projects) is probed through its own project instead, as GitHub's probe does
       with the user's own account (see ``_probe_own_namespace``).
    2. Per top-level group, at most four requests run together: one project where the
       token is Reporter or higher (``GET /groups/:id/projects`` with
       ``with_shared=false``, so a project shared in from another group is not the
       sample), whose own ``*_access_level`` fields say whether its repository,
       releases, CI/CD and environments are enabled, which decides the project-level
       kinds locally; and
       the group's members, issues and merge requests, each requested once. A 403 on
       one of those denies that kind for the group.

    At most ``_MAX_CONCURRENT_GROUPS`` groups are probed at a time. An empty answer or
    a disabled feature isn't a denial (other projects in the group can differ), so it
    leaves those kinds UNKNOWN with the reason.
    """

    def __init__(self, context: ProbeContext) -> None:
        self.context = context
        self.permission_verdict = GitLabKindPermissionVerdict()
        self._group_semaphore = asyncio.Semaphore(_MAX_CONCURRENT_GROUPS)

    async def run(self) -> None:
        required = {
            permission
            for kind in self.context.available_kinds
            for permission in self.permission_verdict.kind_permissions.get(kind, ())
        }
        try:
            client = create_gitlab_client()
        except KeyError as error:
            await self.context.fail(missing_configuration_message(error.args[0]))
            return

        try:
            groups = await self._authenticate(client)
            if groups:
                await asyncio.gather(
                    *(self._probe_group(client, group, required) for group in groups)
                )
            elif not await self._probe_own_namespace(client, required):
                return
        except AuthenticationFailedError as error:
            await self.context.fail(error.message)
            return

        await self.context.update_progress()

    @staticmethod
    async def _authenticate(client: GitLabClient) -> list[dict[str, Any]]:
        """The first call, which doubles as the authentication check. Returns the
        top-level groups the token is a member of."""
        try:
            groups = await client.list_member_groups()
        except HTTPStatusError as error:
            status_code = error.response.status_code
            if status_code == HTTPStatus.UNAUTHORIZED:
                raise AuthenticationFailedError(
                    authentication_failure_message()
                ) from error
            if status_code == HTTPStatus.FORBIDDEN:
                raise AuthenticationFailedError(
                    scope_denied_message(accepted_scopes(error.response))
                ) from error
            if status_code == HTTPStatus.NOT_FOUND:
                raise AuthenticationFailedError(host_not_found_message()) from error
            raise AuthenticationFailedError(
                connection_unverified_message()
            ) from error
        except RequestError as error:
            raise AuthenticationFailedError(
                authentication_unreachable_message(error)
            ) from error
        return _top_level_groups(groups)

    async def _probe_group(
        self, client: GitLabClient, group: dict[str, Any], required: set[str]
    ) -> None:
        async with self._group_semaphore:
            checks = await self.context.add_scopes(
                {GROUP_SCOPE_KEY: group["full_path"]}
            )
            # the listing proved the scope, and that the token reaches this group
            permissions = {READ_API: True, GROUP_ACCESS: True}
            unverified: dict[str, str] = {}
            outcomes = await asyncio.gather(
                self._check_project_features(client, group["id"], required),
                *(
                    self._check_group_endpoint(client, permission, group["id"])
                    for permission in (
                        GROUP_MEMBERS,
                        GROUP_ISSUES,
                        GROUP_MERGE_REQUESTS,
                    )
                    if permission in required
                ),
            )
            for granted, reasons in outcomes:
                permissions.update(granted)
                unverified.update(reasons)
            await self._resolve_checks(checks, permissions, unverified)

    async def _probe_own_namespace(
        self, client: GitLabClient, required: set[str]
    ) -> bool:
        """Probe a token that belongs to no group through one project it is a member
        of: the project's namespace (the user's own, or the group it lives in) is the
        scope. The project kinds are read from the project; the group kinds can't be
        verified without a group, so they are UNKNOWN. Returns False when the probe
        failed and there is nothing more to do."""
        try:
            projects = await client.list_member_projects_sample(REPORTER_ACCESS_LEVEL)
        except (HTTPStatusError, RequestError) as error:
            await self.context.fail(self._unverified_reason("projects", error))
            return False
        if not projects:
            await self.context.fail(nothing_to_verify_message())
            return False

        project = projects[0]
        namespace = project.get("namespace") or {}
        name = (
            namespace.get("full_path")
            or project.get("path_with_namespace")
            or str(project["id"])
        )
        checks = await self.context.add_scopes({GROUP_SCOPE_KEY: name})

        granted, reasons = self._feature_outcome(
            project, [p for p in PROJECT_FEATURES if p in required]
        )
        reasons.update(
            {
                p: no_group_membership_message()
                for p in GROUP_PERMISSIONS
                if p in required
            }
        )
        await self._resolve_checks(checks, {READ_API: True, **granted}, reasons)
        return True

    @classmethod
    async def _check_project_features(
        cls, client: GitLabClient, group_id: int | str, required: set[str]
    ) -> Outcome:
        """Decide the project-level kinds from a sample project of the group."""
        needed = [p for p in PROJECT_FEATURES if p in required]
        if not needed:
            return {}, {}

        try:
            projects = await client.list_group_projects_sample(
                group_id, REPORTER_ACCESS_LEVEL
            )
        except (HTTPStatusError, RequestError) as error:
            reason = cls._unverified_reason(f"groups/{group_id}/projects", error)
            return {}, {p: reason for p in needed}
        if not projects:
            return {}, {p: no_reporter_projects_message() for p in needed}
        return cls._feature_outcome(projects[0], needed)

    @staticmethod
    def _feature_outcome(project: dict[str, Any], needed: list[str]) -> Outcome:
        granted: dict[str, bool] = {}
        reasons: dict[str, str] = {}
        for permission in needed:
            level = project.get(PROJECT_FEATURE_FIELDS[permission])
            if level in ("enabled", "private"):
                granted[permission] = True
            elif level == "disabled":
                reasons[permission] = feature_disabled_message(permission)
            else:
                reasons[permission] = feature_unreported_message(permission)
        return granted, reasons

    @classmethod
    async def _check_group_endpoint(
        cls, client: GitLabClient, permission: str, group_id: int | str
    ) -> Outcome:
        """True when the group's endpoint answers, False when the token is denied
        (403), and the reason when it couldn't be verified."""
        resource = GROUP_RESOURCES[permission].replace(":id", str(group_id))
        try:
            if permission == GROUP_MEMBERS:
                await client.list_group_members_sample(group_id)
            elif permission == GROUP_ISSUES:
                await client.list_group_issues_sample(group_id)
            else:
                assert permission == GROUP_MERGE_REQUESTS
                await client.list_group_merge_requests_sample(group_id)
        except HTTPStatusError as error:
            if error.response.status_code == HTTPStatus.FORBIDDEN:
                return {permission: False}, {}
            return {}, {permission: cls._unverified_reason(resource, error)}
        except RequestError as error:
            return {}, {permission: cls._unverified_reason(resource, error)}
        return {permission: True}, {}

    @staticmethod
    def _unverified_reason(resource: str, error: HTTPStatusError | RequestError) -> str:
        """Why a call left the permission unverified. A rejected token still fails
        the whole probe."""
        if isinstance(error, RequestError):
            return unreachable_message(resource, error)

        status_code = error.response.status_code
        if status_code == HTTPStatus.UNAUTHORIZED:
            raise AuthenticationFailedError(
                authentication_failure_message()
            ) from error
        logger.warning(f"GitLab probe of {resource}: HTTP {status_code}")
        return unexpected_status_message(resource, status_code)

    async def _resolve_checks(
        self,
        checks: list[ProbeCheck],
        permissions: dict[str, bool],
        unverified: dict[str, str],
    ) -> None:
        for check in checks:
            needed = self.permission_verdict.kind_permissions.get(check.kind, ())
            reasons = [unverified[p] for p in needed if p in unverified]
            if reasons:
                check.status = ProbeCheckStatus.UNKNOWN
                check.message = " ".join(reasons)
            else:
                check.status, check.message = self.permission_verdict.verdict(
                    check.kind, permissions
                )
        await self.context.update_progress()
