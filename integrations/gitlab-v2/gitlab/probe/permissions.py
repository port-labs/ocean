import re
from collections.abc import Mapping

import httpx
from port_ocean.core.handlers.port_app_config.validators import (
    get_kind_probe_permissions,
)
from port_ocean.core.probe import KindPermissionVerdict, PermissionCombination

from integration import GitlabPortAppConfig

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


def accepted_scopes(response: httpx.Response) -> str | None:
    """The scopes GitLab says would have worked, from the ``WWW-Authenticate``
    header of an ``insufficient_scope`` 403 (``scope="api read_api"``)."""
    match = re.search(r'scope="([^"]+)"', response.headers.get("www-authenticate", ""))
    return match.group(1) if match else None


class GitLabKindPermissionVerdict(KindPermissionVerdict):
    def load_kind_permissions(self) -> Mapping[str, tuple[str, ...]]:
        return get_kind_probe_permissions(GitlabPortAppConfig)

    @property
    def combination(self) -> PermissionCombination:
        return PermissionCombination.AND

    def granted_message(self, granted: tuple[str, ...]) -> str:
        return "GitLab access verified: " + ", ".join(granted)
