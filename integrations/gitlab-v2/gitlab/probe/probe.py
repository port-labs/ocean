import asyncio
from http import HTTPStatus
from typing import Any

from httpx import HTTPStatusError, RequestError
from loguru import logger
from port_ocean.core.probe import ProbeCheck, ProbeCheckStatus, ProbeContext

from gitlab.clients.client_factory import create_gitlab_client
from gitlab.clients.gitlab_client import GitLabClient
from gitlab.probe.permissions import (
    FEATURE_NAMES,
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
    """Verifies the GitLab token and what it can read in each group.

    ``GET /groups`` authenticates the token. A rejected token, wrong host, rate limit,
    server error, unreachable GitLab, or 403 (missing ``read_api`` or ``api``) fails
    the probe. Returned groups confirm ``read_api`` and the ``group`` kind. A token in
    no group is probed through its own project (``_probe_own_namespace``).

    Each top-level group then makes at most four unretried calls: one
    Reporter-or-higher project (``with_shared=false``), whose ``*_access_level``
    fields decide the project-level kinds, plus members, issues, and merge requests.
    A 403 denies that kind. An empty answer or a disabled feature stays UNKNOWN. At
    most ``_MAX_CONCURRENT_GROUPS`` groups run at a time.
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
            client = self._create_client()
            groups = await self._authenticate(client)
            if groups:
                await asyncio.gather(
                    *(self._probe_group(client, group, required) for group in groups)
                )
            else:
                await self._probe_own_namespace(client, required)
        except AuthenticationFailedError as error:
            await self.context.fail(error.message)

    @staticmethod
    def _create_client() -> GitLabClient:
        try:
            return create_gitlab_client()
        except KeyError as error:
            setting = error.args[0].removeprefix("gitlab_")
            raise AuthenticationFailedError(
                f"GitLab {setting} is not configured. "
                "Set it in the integration config."
            ) from error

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
                    "Failed to verify GitLab authentication. "
                    "Ensure the token is valid and the GitLab host matches the "
                    "instance that issued it."
                ) from error
            if status_code == HTTPStatus.FORBIDDEN:
                message = (
                    "Failed to verify GitLab authentication. "
                    "Ensure the token has the read_api (or api) scope."
                )
                if accepted := accepted_scopes(error.response):
                    message += f" Required scope(s): {accepted}."
                raise AuthenticationFailedError(message) from error
            if status_code == HTTPStatus.NOT_FOUND:
                raise AuthenticationFailedError(
                    "Could not find the GitLab API at the configured GitLab host, "
                    "please ensure the GitLab host is correct."
                ) from error
            raise AuthenticationFailedError(
                "Could not verify the connection to GitLab. "
                "Ensure the GitLab host is correct and that GitLab is reachable."
            ) from error
        except RequestError as error:
            raise AuthenticationFailedError(
                f"GitLab could not be reached while verifying authentication: {error}"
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
    ) -> None:
        """Probe a token that belongs to no group through one project it is a member
        of: the project's namespace (the user's own, or the group it lives in) is the
        scope. The project kinds are read from the project; the group kinds can't be
        verified without a group, so they are UNKNOWN."""
        try:
            projects = await client.list_member_projects_sample(REPORTER_ACCESS_LEVEL)
        except (HTTPStatusError, RequestError) as error:
            await self.context.fail(self._unverified_reason("projects", error))
            return
        if not projects:
            await self.context.fail(
                "The token is not a member of any GitLab group and has no project "
                "with Reporter or higher access, so there is nothing to verify."
            )
            return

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
                p: (
                    "The token is not a member of any GitLab group, so group access "
                    "couldn't be verified. The checks cover the namespace of the "
                    "token's own project."
                )
                for p in GROUP_PERMISSIONS
                if p in required
            }
        )
        await self._resolve_checks(checks, {READ_API: True, **granted}, reasons)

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
            reason = (
                "No project with Reporter or higher access was found in this group, "
                "so project access couldn't be verified."
            )
            return {}, {p: reason for p in needed}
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
                reasons[permission] = (
                    f"The {FEATURE_NAMES[permission]} feature is disabled on the "
                    "sample project of the group (a project with Reporter or higher "
                    "access), so access couldn't be verified."
                )
            else:
                reasons[permission] = (
                    f"GitLab didn't report whether the {FEATURE_NAMES[permission]} "
                    "feature is enabled on the sample project, so access couldn't "
                    "be verified."
                )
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
            return (
                f"GitLab could not be reached while checking GET /{resource}: {error}"
            )

        status_code = error.response.status_code
        if status_code == HTTPStatus.UNAUTHORIZED:
            raise AuthenticationFailedError(
                "Failed to verify GitLab authentication. "
                "Ensure the token is valid and the GitLab host matches the "
                "instance that issued it."
            ) from error
        logger.warning(f"GitLab probe of {resource}: HTTP {status_code}")
        if status_code == HTTPStatus.TOO_MANY_REQUESTS:
            return (
                f"GitLab rate limited GET /{resource}, so access couldn't be verified."
            )
        return f"GET /{resource} returned HTTP {status_code}, so access couldn't be verified."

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
