import httpx
from port_ocean.core.handlers.port_app_config.validators import (
    get_port_app_config_kinds,
)
from port_ocean.core.probe import ProbeCheckStatus

from gitlab.probe.permissions import (
    GROUP_ISSUES,
    PROJECT_FEATURE_FIELDS,
    PROJECT_FEATURES,
    READ_API,
    REPOSITORY,
    GitLabKindPermissionVerdict,
    accepted_scopes,
    scope_denied_message,
)
from integration import GitlabPortAppConfig
from tests.probe.conftest import (
    ALL_KINDS,
    BUILD_KINDS,
    DEPLOYMENT_KINDS,
    GROUP_KINDS,
    ISSUE_KINDS,
    MEMBER_KINDS,
    MERGE_REQUEST_KINDS,
    RELEASE_KINDS,
    REPOSITORY_KINDS,
    SCOPE_ONLY_KINDS,
)


def test_every_kind_declares_its_probe_permissions() -> None:
    kind_permissions = GitLabKindPermissionVerdict().kind_permissions

    assert set(kind_permissions) == set(get_port_app_config_kinds(GitlabPortAppConfig))
    assert set(kind_permissions) == set(ALL_KINDS)
    assert all(READ_API in permissions for permissions in kind_permissions.values())


def test_kinds_are_grouped_by_what_decides_them() -> None:
    kind_permissions = GitLabKindPermissionVerdict().kind_permissions
    expected = {
        (READ_API,): SCOPE_ONLY_KINDS,
        (READ_API, "repository"): REPOSITORY_KINDS,
        (READ_API, "builds"): BUILD_KINDS,
        (READ_API, "releases"): RELEASE_KINDS,
        (READ_API, "environments"): DEPLOYMENT_KINDS,
        (READ_API, "group_access"): GROUP_KINDS,
        (READ_API, "group_members"): MEMBER_KINDS,
        (READ_API, "group_issues"): ISSUE_KINDS,
        (READ_API, "group_merge_requests"): MERGE_REQUEST_KINDS,
    }

    for permissions, kinds in expected.items():
        for kind in kinds:
            assert kind_permissions[kind] == permissions, kind


def test_every_project_feature_has_its_access_level_field() -> None:
    assert set(PROJECT_FEATURE_FIELDS) == set(PROJECT_FEATURES)
    assert all(
        field.endswith("_access_level") for field in PROJECT_FEATURE_FIELDS.values()
    )


def test_verdict_messages_name_what_was_verified() -> None:
    verdict = GitLabKindPermissionVerdict()

    status, message = verdict.verdict("tag", {READ_API: True, REPOSITORY: True})
    assert status is ProbeCheckStatus.SUCCESS
    assert message == "GitLab access verified: read_api scope, repository access"

    status, message = verdict.verdict("issue", {READ_API: True, GROUP_ISSUES: False})
    assert status is ProbeCheckStatus.FAILURE
    assert message == "Missing permission(s): group issues access"


def test_unmapped_kind_is_unknown() -> None:
    status, _ = GitLabKindPermissionVerdict().verdict("somethingNew", {})
    assert status is ProbeCheckStatus.UNKNOWN


def test_accepted_scopes_come_from_the_www_authenticate_header() -> None:
    response = httpx.Response(
        403,
        headers={
            "WWW-Authenticate": 'Bearer realm="API", error="insufficient_scope", '
            'scope="api read_api"'
        },
    )

    assert accepted_scopes(response) == "api read_api"
    assert accepted_scopes(httpx.Response(403)) is None
    assert scope_denied_message("api read_api").endswith(
        "GitLab accepts: api read_api."
    )
    assert "accepts" not in scope_denied_message(None)
