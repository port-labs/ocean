from typing import Any
from collections.abc import Callable

import pytest
from port_ocean.core.probe import ProbeCheckStatus, ProbeContext, ProbeStatus

from gitlab.probe.probe import GitLabPermissionProbe
from tests.probe.conftest import (
    ALL_KINDS,
    BUILD_KINDS,
    DEPLOYMENT_KINDS,
    GROUP_LEVEL_KINDS,
    ISSUE_KINDS,
    MEMBER_KINDS,
    MERGE_REQUEST_KINDS,
    PROJECT_FEATURE_KINDS,
    RELEASE_KINDS,
    REPOSITORY_KINDS,
    PERSONAL_PROJECT,
    SAMPLE_GROUP,
    SAMPLE_GROUP_ID,
    SAMPLE_PROJECT,
    SCOPE_ONLY_KINDS,
    http_status_error,
    request_error,
)

SetClient = Callable[..., Any]

OTHER_GROUP = {"id": 3, "full_path": "beta", "parent_id": None}


def statuses(
    context: ProbeContext, group: str | None = None
) -> dict[str, ProbeCheckStatus]:
    return {
        check.kind: check.status
        for check in context.checks
        if group is None or check.scopes == {"group": group}
    }


def kinds_with(
    context: ProbeContext, status: ProbeCheckStatus, group: str | None = None
) -> set[str]:
    return {kind for kind, value in statuses(context, group).items() if value is status}


def message_of(context: ProbeContext, kind: str, group: str = "acme") -> str:
    check = next(
        c for c in context.checks if c.kind == kind and c.scopes == {"group": group}
    )
    assert check.message is not None
    return check.message


@pytest.mark.asyncio
async def test_every_kind_is_verified_in_a_group_scope(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    client = set_client()

    await GitLabPermissionProbe(probe_context).run()

    client.list_member_groups.assert_awaited_once()
    client.list_group_projects_sample.assert_awaited_once_with(SAMPLE_GROUP_ID, 20)
    client.list_group_members_sample.assert_awaited_once_with(SAMPLE_GROUP_ID)
    client.list_group_issues_sample.assert_awaited_once_with(SAMPLE_GROUP_ID)
    client.list_group_merge_requests_sample.assert_awaited_once_with(SAMPLE_GROUP_ID)
    assert set(statuses(probe_context)) == set(ALL_KINDS)
    assert set(statuses(probe_context).values()) == {ProbeCheckStatus.SUCCESS}
    assert all(c.scopes == {"group": "acme"} for c in probe_context.checks)
    assert probe_context.status is ProbeStatus.IN_PROGRESS
    assert message_of(probe_context, "project") == "GitLab access verified: read_api"
    assert message_of(probe_context, "tag") == (
        "GitLab access verified: read_api, repository"
    )
    assert message_of(probe_context, "issue") == (
        "GitLab access verified: read_api, group_issues"
    )
    assert message_of(probe_context, "group") == (
        "GitLab access verified: read_api, group_access"
    )


@pytest.mark.asyncio
async def test_each_group_is_verified_on_its_own(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    """A denial in one group must not be hidden by, or spread to, another group."""

    async def issues(group_id: int) -> list[Any]:
        if group_id == OTHER_GROUP["id"]:
            raise http_status_error(403)
        return []

    client = set_client(list_member_groups=[SAMPLE_GROUP, OTHER_GROUP])
    client.list_group_issues_sample.side_effect = issues

    await GitLabPermissionProbe(probe_context).run()

    assert kinds_with(probe_context, ProbeCheckStatus.FAILURE, "beta") == set(
        ISSUE_KINDS
    )
    assert kinds_with(probe_context, ProbeCheckStatus.FAILURE, "acme") == set()
    assert set(statuses(probe_context, "acme").values()) == {ProbeCheckStatus.SUCCESS}
    assert len(probe_context.checks) == 2 * len(ALL_KINDS)


@pytest.mark.asyncio
async def test_a_group_whose_parent_is_also_listed_is_not_probed_again(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    subgroup = {"id": 9, "full_path": "acme/sub", "parent_id": SAMPLE_GROUP_ID}
    set_client(list_member_groups=[SAMPLE_GROUP, subgroup])

    await GitLabPermissionProbe(probe_context).run()

    assert {c.scopes["group"] for c in probe_context.checks} == {"acme"}


@pytest.mark.asyncio
async def test_a_subgroup_without_its_parent_is_probed(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    subgroup = {"id": 9, "full_path": "acme/sub", "parent_id": 1}
    client = set_client(list_member_groups=[subgroup])

    await GitLabPermissionProbe(probe_context).run()

    assert {c.scopes["group"] for c in probe_context.checks} == {"acme/sub"}
    client.list_group_issues_sample.assert_awaited_once_with(9)


@pytest.mark.asyncio
async def test_groups_pending_deletion_are_not_probed(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    gone = {**OTHER_GROUP, "marked_for_deletion_on": "2026-12-01"}
    set_client(list_member_groups=[SAMPLE_GROUP, gone])

    await GitLabPermissionProbe(probe_context).run()

    assert {c.scopes["group"] for c in probe_context.checks} == {"acme"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("field", "kinds", "feature"),
    [
        ("repository_access_level", REPOSITORY_KINDS, "repository"),
        ("releases_access_level", RELEASE_KINDS, "releases"),
        ("builds_access_level", BUILD_KINDS, "builds"),
        ("environments_access_level", DEPLOYMENT_KINDS, "environments"),
    ],
)
async def test_disabled_feature_leaves_only_its_kinds_unknown(
    probe_context: ProbeContext,
    set_client: SetClient,
    field: str,
    kinds: list[str],
    feature: str,
) -> None:
    set_client(list_group_projects_sample=[{**SAMPLE_PROJECT, field: "disabled"}])

    await GitLabPermissionProbe(probe_context).run()

    assert kinds_with(probe_context, ProbeCheckStatus.UNKNOWN) == set(kinds)
    assert kinds_with(probe_context, ProbeCheckStatus.SUCCESS) == set(ALL_KINDS) - set(
        kinds
    )
    assert feature in message_of(probe_context, kinds[0])
    assert "disabled" in message_of(probe_context, kinds[0])


@pytest.mark.asyncio
async def test_feature_levels_gitlab_does_not_report_are_unknown(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    set_client(list_group_projects_sample=[{"id": 1}])

    await GitLabPermissionProbe(probe_context).run()

    assert kinds_with(probe_context, ProbeCheckStatus.UNKNOWN) == set(
        PROJECT_FEATURE_KINDS
    )
    assert "didn't report" in message_of(probe_context, "tag")


@pytest.mark.asyncio
async def test_group_without_a_reporter_project_leaves_the_project_kinds_unknown(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    set_client(list_group_projects_sample=[])

    await GitLabPermissionProbe(probe_context).run()

    assert kinds_with(probe_context, ProbeCheckStatus.UNKNOWN) == set(
        PROJECT_FEATURE_KINDS
    )
    assert kinds_with(probe_context, ProbeCheckStatus.SUCCESS) == set(
        SCOPE_ONLY_KINDS + GROUP_LEVEL_KINDS
    )
    assert "No project with Reporter" in message_of(probe_context, "tag")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "kinds"),
    [
        ("list_group_members_sample", MEMBER_KINDS),
        ("list_group_issues_sample", ISSUE_KINDS),
        ("list_group_merge_requests_sample", MERGE_REQUEST_KINDS),
    ],
)
async def test_denied_group_endpoint_fails_only_its_kinds(
    probe_context: ProbeContext, set_client: SetClient, method: str, kinds: list[str]
) -> None:
    set_client(**{method: http_status_error(403)})

    await GitLabPermissionProbe(probe_context).run()

    assert kinds_with(probe_context, ProbeCheckStatus.FAILURE) == set(kinds)
    assert kinds_with(probe_context, ProbeCheckStatus.SUCCESS) == set(ALL_KINDS) - set(
        kinds
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [404, 429, 500])
async def test_unavailable_group_endpoint_is_unknown_for_its_kinds(
    probe_context: ProbeContext, set_client: SetClient, status_code: int
) -> None:
    set_client(list_group_issues_sample=http_status_error(status_code))

    await GitLabPermissionProbe(probe_context).run()

    assert kinds_with(probe_context, ProbeCheckStatus.UNKNOWN) == set(ISSUE_KINDS)
    expected = "rate limited" if status_code == 429 else f"HTTP {status_code}"
    assert expected in message_of(probe_context, "issue")


@pytest.mark.asyncio
async def test_network_error_on_a_group_endpoint_is_unknown(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    set_client(list_group_members_sample=request_error())

    await GitLabPermissionProbe(probe_context).run()

    assert kinds_with(probe_context, ProbeCheckStatus.UNKNOWN) == set(MEMBER_KINDS)
    assert "could not be reached" in message_of(probe_context, "member")


@pytest.mark.asyncio
async def test_failed_project_listing_is_unknown_for_the_project_kinds(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    set_client(list_group_projects_sample=http_status_error(500))

    await GitLabPermissionProbe(probe_context).run()

    assert kinds_with(probe_context, ProbeCheckStatus.UNKNOWN) == set(
        PROJECT_FEATURE_KINDS
    )


@pytest.mark.asyncio
async def test_missing_scope_fails_the_probe_with_the_accepted_scopes(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    client = set_client(
        list_member_groups=http_status_error(
            403,
            "groups",
            {
                "WWW-Authenticate": 'Bearer realm="API", error="insufficient_scope", '
                'scope="api read_api"'
            },
        )
    )

    await GitLabPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED
    assert "read_api" in (probe_context.message or "")
    assert "Required scope(s): api read_api." in (probe_context.message or "")
    assert probe_context.checks == []
    client.list_group_members_sample.assert_not_awaited()


@pytest.mark.asyncio
async def test_unauthorized_fails_the_probe_after_one_call(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    client = set_client(list_member_groups=http_status_error(401))

    await GitLabPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED
    assert probe_context.message is not None
    assert probe_context.message.startswith("Failed to verify GitLab authentication.")
    assert "token is valid" in probe_context.message
    client.list_group_projects_sample.assert_not_awaited()


@pytest.mark.asyncio
async def test_wrong_host_fails_the_probe(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    set_client(list_member_groups=http_status_error(404))

    await GitLabPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED
    assert "GitLab host is correct" in (probe_context.message or "")


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [429, 500, 503])
async def test_failed_authentication_call_fails_the_probe(
    probe_context: ProbeContext, set_client: SetClient, status_code: int
) -> None:
    set_client(list_member_groups=http_status_error(status_code))

    await GitLabPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED
    assert (probe_context.message or "").startswith(
        "Could not verify the connection to GitLab."
    )


@pytest.mark.asyncio
async def test_unreachable_gitlab_fails_the_probe(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    set_client(list_member_groups=request_error())

    await GitLabPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED
    assert "could not be reached while verifying authentication" in (
        probe_context.message or ""
    )


@pytest.mark.asyncio
async def test_token_without_a_group_is_probed_through_its_own_namespace(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    client = set_client(list_member_groups=[])

    await GitLabPermissionProbe(probe_context).run()

    client.list_member_projects_sample.assert_awaited_once_with(20)
    client.list_group_projects_sample.assert_not_awaited()
    client.list_group_issues_sample.assert_not_awaited()
    assert probe_context.status is ProbeStatus.IN_PROGRESS
    assert {c.scopes["group"] for c in probe_context.checks} == {"jane"}
    assert kinds_with(probe_context, ProbeCheckStatus.SUCCESS, "jane") == set(
        SCOPE_ONLY_KINDS + PROJECT_FEATURE_KINDS
    )
    assert kinds_with(probe_context, ProbeCheckStatus.UNKNOWN, "jane") == set(
        GROUP_LEVEL_KINDS
    )
    assert "not a member of any GitLab group" in message_of(
        probe_context, "issue", "jane"
    )


@pytest.mark.asyncio
async def test_own_namespace_reads_the_project_features(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    set_client(
        list_member_groups=[],
        list_member_projects_sample=[
            {**PERSONAL_PROJECT, "repository_access_level": "disabled"}
        ],
    )

    await GitLabPermissionProbe(probe_context).run()

    assert kinds_with(probe_context, ProbeCheckStatus.UNKNOWN, "jane") == set(
        REPOSITORY_KINDS + GROUP_LEVEL_KINDS
    )


@pytest.mark.asyncio
async def test_own_namespace_falls_back_to_the_project_path(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    set_client(
        list_member_groups=[],
        list_member_projects_sample=[{**SAMPLE_PROJECT, "id": 9}],
    )

    await GitLabPermissionProbe(probe_context).run()

    assert {c.scopes["group"] for c in probe_context.checks} == {"9"}


@pytest.mark.asyncio
async def test_only_the_calls_the_selected_kinds_need_are_made_without_a_group(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    client = set_client(list_member_groups=[])
    probe_context.available_kinds = ["project"]

    await GitLabPermissionProbe(probe_context).run()

    client.list_member_projects_sample.assert_awaited_once()
    assert statuses(probe_context, "jane") == {"project": ProbeCheckStatus.SUCCESS}


@pytest.mark.asyncio
async def test_token_without_a_group_or_a_project_fails_the_probe(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    set_client(list_member_groups=[], list_member_projects_sample=[])

    await GitLabPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED
    assert "not a member of any GitLab group" in (probe_context.message or "")
    assert "nothing to verify" in (probe_context.message or "")
    assert probe_context.checks == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (http_status_error(401), "Failed to verify GitLab authentication."),
        (http_status_error(500), "HTTP 500"),
        (request_error(), "could not be reached"),
    ],
)
async def test_failed_own_project_listing_fails_the_probe(
    probe_context: ProbeContext,
    set_client: SetClient,
    error: Exception,
    expected: str,
) -> None:
    set_client(list_member_groups=[], list_member_projects_sample=error)

    await GitLabPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED
    assert expected in (probe_context.message or "")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method", ["list_group_projects_sample", "list_group_issues_sample"]
)
async def test_token_rejected_after_the_first_call_fails_the_probe(
    probe_context: ProbeContext, set_client: SetClient, method: str
) -> None:
    set_client(**{method: http_status_error(401, "x")})

    await GitLabPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED
    assert "Failed to verify GitLab authentication." in (probe_context.message or "")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kinds", "called", "not_called"),
    [
        (
            ["project"],
            [],
            [
                "list_group_projects_sample",
                "list_group_members_sample",
                "list_group_issues_sample",
                "list_group_merge_requests_sample",
            ],
        ),
        (
            ["tag"],
            ["list_group_projects_sample"],
            [
                "list_group_members_sample",
                "list_group_issues_sample",
                "list_group_merge_requests_sample",
            ],
        ),
        (
            ["issue"],
            ["list_group_issues_sample"],
            [
                "list_group_projects_sample",
                "list_group_members_sample",
                "list_group_merge_requests_sample",
            ],
        ),
        (
            ["group"],
            [],
            [
                "list_group_projects_sample",
                "list_group_members_sample",
                "list_group_issues_sample",
                "list_group_merge_requests_sample",
            ],
        ),
    ],
)
async def test_only_the_calls_the_selected_kinds_need_are_made(
    probe_context: ProbeContext,
    set_client: SetClient,
    kinds: list[str],
    called: list[str],
    not_called: list[str],
) -> None:
    client = set_client()
    probe_context.available_kinds = kinds

    await GitLabPermissionProbe(probe_context).run()

    client.list_member_groups.assert_awaited_once()
    for method in called:
        getattr(client, method).assert_awaited_once()
    for method in not_called:
        getattr(client, method).assert_not_awaited()
    assert set(statuses(probe_context)) == set(kinds)
    assert set(statuses(probe_context).values()) == {ProbeCheckStatus.SUCCESS}


@pytest.mark.asyncio
async def test_missing_configuration_fails_the_probe(
    probe_context: ProbeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    def create() -> None:
        raise KeyError("gitlab_token")

    monkeypatch.setattr("gitlab.probe.probe.create_gitlab_client", create)

    await GitLabPermissionProbe(probe_context).run()

    assert probe_context.status is ProbeStatus.FAILED
    assert probe_context.message == (
        "GitLab token is not configured. Set it in the integration config."
    )


@pytest.mark.asyncio
async def test_unmapped_kind_is_unknown_without_calls(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    client = set_client()
    probe_context.available_kinds = ["mystery"]

    await GitLabPermissionProbe(probe_context).run()

    assert kinds_with(probe_context, ProbeCheckStatus.UNKNOWN) == {"mystery"}
    client.list_group_issues_sample.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_empty_repository_does_not_change_the_repository_kinds(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    """Access is the same whether or not the repository has content."""
    set_client(list_group_projects_sample=[{**SAMPLE_PROJECT, "empty_repo": True}])

    await GitLabPermissionProbe(probe_context).run()

    assert set(statuses(probe_context).values()) == {ProbeCheckStatus.SUCCESS}


@pytest.mark.asyncio
async def test_every_group_is_probed(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    groups = [
        {"id": i, "full_path": f"group-{i}", "parent_id": None} for i in range(1, 26)
    ]
    client = set_client(list_member_groups=groups)
    probe_context.available_kinds = ["issue"]

    await GitLabPermissionProbe(probe_context).run()

    assert [c.scopes["group"] for c in probe_context.checks] == [
        f"group-{i}" for i in range(1, 26)
    ]
    assert client.list_group_issues_sample.await_count == 25


@pytest.mark.asyncio
async def test_no_message_when_every_group_is_probed(
    probe_context: ProbeContext, set_client: SetClient
) -> None:
    set_client()

    await GitLabPermissionProbe(probe_context).run()

    assert probe_context.message is None
