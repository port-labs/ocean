import re
from collections.abc import Mapping
from http import HTTPStatus

import httpx
from port_ocean.core.handlers.port_app_config.validators import (
    get_kind_probe_permissions,
)
from port_ocean.core.probe import KindPermissionVerdict, PermissionCombination

from integration import GitlabPortAppConfig

# GitLab can't be asked what a token may do per kind, so the probe derives these
# permissions, per group, from a few real calls (see GitLabPermissionProbe).
#
# From the first call, GET /groups:
READ_API = "read_api"  # the token, the host and the read_api (or api) scope work
GROUP_ACCESS = "group_access"  # the token is a member of the group
# From a sample project of the group (its *_access_level fields):
REPOSITORY = "repository"  # tags, branches, files, folders
RELEASES = "releases"
BUILDS = "builds"  # pipelines and jobs
ENVIRONMENTS = "environments"  # deployments
# From the group's own endpoints:
GROUP_MEMBERS = "group_members"
GROUP_ISSUES = "group_issues"
GROUP_MERGE_REQUESTS = "group_merge_requests"

REPORTER_ACCESS_LEVEL = 20
GROUP_SCOPE_KEY = "group"

PROJECT_FEATURES = (REPOSITORY, RELEASES, BUILDS, ENVIRONMENTS)
GROUP_PERMISSIONS = (GROUP_ACCESS, GROUP_MEMBERS, GROUP_ISSUES, GROUP_MERGE_REQUESTS)

# The project field that says whether the feature is available on the project.
PROJECT_FEATURE_FIELDS = {
    REPOSITORY: "repository_access_level",
    RELEASES: "releases_access_level",
    BUILDS: "builds_access_level",
    ENVIRONMENTS: "environments_access_level",
}
FEATURE_NAMES = {
    REPOSITORY: "repository",
    RELEASES: "releases",
    BUILDS: "CI/CD (pipelines and jobs)",
    ENVIRONMENTS: "environments (deployments)",
}
GROUP_RESOURCES = {
    GROUP_MEMBERS: "groups/:id/members",
    GROUP_ISSUES: "groups/:id/issues",
    GROUP_MERGE_REQUESTS: "groups/:id/merge_requests",
}

PERMISSION_DESCRIPTIONS = {
    READ_API: "read_api scope",
    REPOSITORY: "repository access",
    RELEASES: "releases access",
    BUILDS: "pipelines and jobs access",
    ENVIRONMENTS: "deployments access",
    GROUP_ACCESS: "group access",
    GROUP_MEMBERS: "group members access",
    GROUP_ISSUES: "group issues access",
    GROUP_MERGE_REQUESTS: "group merge requests access",
}

CONFIGURATION_NAMES = {"gitlab_token": "token", "gitlab_host": "host"}


def missing_configuration_message(setting: str) -> str:
    name = CONFIGURATION_NAMES.get(setting, setting)
    return f"GitLab {name} is not configured. Set it in the integration config."


def authentication_failure_message(status_code: int) -> str:
    return (
        f"Failed to verify GitLab authentication (HTTP {status_code}): the token was "
        "rejected. Ensure the token is valid and not expired, and that the GitLab "
        "host matches the instance that issued it."
    )


def host_not_found_message() -> str:
    return (
        "Could not find the GitLab API at the configured GitLab host (HTTP 404), "
        "please ensure the GitLab host is correct."
    )


def connection_unverified_message(status_code: int) -> str:
    return (
        f"Could not verify the connection to GitLab (HTTP {status_code}). "
        "Ensure the GitLab host is correct and that GitLab is reachable."
    )


def authentication_unreachable_message(error: Exception) -> str:
    return f"GitLab could not be reached while verifying authentication: {error}"


def accepted_scopes(response: httpx.Response) -> str | None:
    """The scopes GitLab says would have worked, from the ``WWW-Authenticate``
    header of an ``insufficient_scope`` 403 (``scope="api read_api"``)."""
    match = re.search(r'scope="([^"]+)"', response.headers.get("www-authenticate", ""))
    return match.group(1) if match else None


def scope_denied_message(accepted: str | None) -> str:
    message = (
        "The token can't read the GitLab API (HTTP 403). Grant the `read_api` "
        "(or `api`) scope."
    )
    return f"{message} GitLab accepts: {accepted}." if accepted else message


def unexpected_status_message(resource: str, status_code: int) -> str:
    if status_code == HTTPStatus.TOO_MANY_REQUESTS:
        return f"GitLab rate limited GET /{resource}, so access couldn't be verified."
    return (
        f"GET /{resource} returned HTTP {status_code}, so access couldn't be verified."
    )


def unreachable_message(resource: str, error: Exception) -> str:
    return f"GitLab could not be reached while checking GET /{resource}: {error}"


def no_groups_message() -> str:
    return (
        "The token is not a member of any GitLab group, so there is nothing to "
        "verify. Use a token of a user who belongs to a group (a project access "
        "token can only reach its own project)."
    )


def too_many_groups_message(probed: int, total: int) -> str:
    return (
        f"Checked {probed} of {total} top-level groups the token belongs to (the first ones "
        "GitLab lists). The remaining groups were not checked."
    )


def no_reporter_projects_message() -> str:
    return (
        "No project with Reporter or higher access was found in this group, so "
        "project access couldn't be verified."
    )


def feature_disabled_message(permission: str) -> str:
    return (
        f"The {FEATURE_NAMES[permission]} feature is disabled on the sample project "
        "of the group (a project with Reporter or higher access), so access couldn't "
        "be verified."
    )


def feature_unreported_message(permission: str) -> str:
    return (
        f"GitLab didn't report whether the {FEATURE_NAMES[permission]} feature is "
        "enabled on the sample project, so access couldn't be verified."
    )


class GitLabKindPermissionVerdict(KindPermissionVerdict):
    def load_kind_permissions(self) -> Mapping[str, tuple[str, ...]]:
        return get_kind_probe_permissions(GitlabPortAppConfig)

    @property
    def combination(self) -> PermissionCombination:
        return PermissionCombination.AND

    def granted_message(self, granted: tuple[str, ...]) -> str:
        descriptions = (PERMISSION_DESCRIPTIONS.get(p, p) for p in granted)
        return "GitLab access verified: " + ", ".join(descriptions)

    def denied_message(self, denied: tuple[str, ...]) -> str:
        descriptions = (PERMISSION_DESCRIPTIONS.get(p, p) for p in denied)
        return "Missing permission(s): " + ", ".join(descriptions)
