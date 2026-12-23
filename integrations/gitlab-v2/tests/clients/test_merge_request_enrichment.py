import asyncio
from typing import Any
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from gitlab.helpers.merge_request_checks import GitlabPipelineJob
from port_ocean.context.ocean import initialize_port_ocean_context
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError

from gitlab.clients.gitlab_client import GitLabClient
from gitlab.helpers.merge_request_commits import normalize_merge_request_commit
from gitlab.helpers.merge_request_review import (
    GitlabMergeRequestApprovals,
    GitlabMergeRequestDiffVersion,
)
from integration import GitlabMergeRequestSelector


def _mr_selector(**overrides: object) -> GitlabMergeRequestSelector:
    return GitlabMergeRequestSelector.parse_obj({"query": "true", **overrides})


@pytest.fixture(autouse=True)
def mock_ocean_context() -> None:
    try:
        mock_app = MagicMock()
        mock_app.config.integration.config = {
            "gitlab_host": "https://gitlab.example.com",
            "gitlab_token": "test-token",
        }
        mock_app.cache_provider = AsyncMock()
        mock_app.cache_provider.get.return_value = None
        initialize_port_ocean_context(mock_app)
    except PortOceanContextAlreadyInitializedError:
        pass


async def async_mock_generator(items: list[Any]) -> AsyncGenerator[Any, None]:
    for item in items:
        yield item


def _merge_request(
    *,
    mr_id: int = 1,
    iid: int = 2,
    project_id: int = 123,
    author_id: int = 22245283,
) -> dict[str, Any]:
    return {
        "id": mr_id,
        "iid": iid,
        "project_id": project_id,
        "title": f"MR {iid}",
        "author": {"id": author_id, "username": "author"},
    }


@pytest.mark.asyncio
class TestMergeRequestClientMethods:
    @pytest.fixture
    def client(self) -> GitLabClient:
        return GitLabClient("https://gitlab.example.com", "test-token")

    async def test_get_merge_request_commits_paginates_fully(
        self, client: GitLabClient
    ) -> None:
        page_one = [{"id": "newest", "created_at": "2026-09-09T18:00:00.000+00:00"}]
        page_two = [{"id": "oldest", "created_at": "2026-09-08T10:00:00.000+00:00"}]

        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            return_value=async_mock_generator([page_one, page_two]),
        ) as mock_paginated:
            result = await client.get_merge_request_commits(123, 2)

        assert [commit["id"] for commit in result] == ["newest", "oldest"]
        mock_paginated.assert_called_once_with("123", "merge_requests/2/commits")

    async def test_get_merge_request_notes_paginates_fully(
        self, client: GitLabClient
    ) -> None:
        page_one = [{"id": i, "body": "assigned to @x"} for i in range(100)]
        page_two = [
            {
                "id": 101,
                "body": "approved this merge request",
                "system": True,
                "created_at": "2026-09-09T18:49:31.754Z",
                "author": {"id": 1001},
            }
        ]

        with patch.object(
            client.rest,
            "get_paginated_project_resource",
            return_value=async_mock_generator([page_one, page_two]),
        ) as mock_paginated:
            result = await client.get_merge_request_notes(123, 2)

        assert len(result) == 101
        assert result[-1]["body"] == "approved this merge request"
        mock_paginated.assert_called_once_with(
            "123",
            "merge_requests/2/notes",
            params={"sort": "asc", "order_by": "created_at"},
        )

    async def test_get_merge_request_notes_pagination_via_send_api_request(
        self, client: GitLabClient
    ) -> None:
        page_one = [{"id": i} for i in range(100)]
        page_two = [{"id": 100}, {"id": 101}]

        async def fake_send(
            method: str,
            path: str,
            params: dict[str, Any] | None = None,
            data: dict[str, Any] | None = None,
        ) -> list[dict[str, Any]]:
            page = (params or {}).get("page", 1)
            if page == 1:
                return page_one
            if page == 2:
                return page_two
            return []

        with patch.object(client.rest, "send_api_request", side_effect=fake_send):
            result = await client.get_merge_request_notes(123, 2)

        assert [note["id"] for note in result] == list(range(100)) + [100, 101]


@pytest.mark.asyncio
class TestEnrichMergeRequests:
    @pytest.fixture
    def client(self) -> GitLabClient:
        client = GitLabClient("https://gitlab.example.com", "test-token")
        # Review discussion also fetches approvals; stub it so no test hits the network.
        setattr(client, "get_merge_request_approvals", AsyncMock(return_value=None))
        return client

    async def test_flags_off_makes_no_api_calls_and_attaches_no_fields(
        self, client: GitLabClient
    ) -> None:
        batch = [_merge_request()]

        with (
            patch.object(
                client, "get_merge_request_commits", AsyncMock()
            ) as mock_commits,
            patch.object(client, "get_merge_request_notes", AsyncMock()) as mock_notes,
        ):
            result = await client.enrich_merge_requests(batch, selector=_mr_selector())

        assert result == batch
        assert "__commits" not in result[0]
        assert "__notes" not in result[0]
        mock_commits.assert_not_called()
        mock_notes.assert_not_called()

    async def test_commits_flag_attaches_normalized_commits(
        self, client: GitLabClient
    ) -> None:
        batch = [_merge_request()]
        later = {
            "id": "later",
            "authored_date": "2026-09-09T18:25:11.000+00:00",
            "author_name": "Later Author",
        }
        earlier = {
            "id": "earlier",
            "authored_date": "2026-09-08T10:00:00.000+00:00",
            "author_name": "Earlier Author",
        }

        with (
            patch.object(
                client,
                "get_merge_request_commits",
                AsyncMock(return_value=[later, earlier]),
            ) as mock_commits,
            patch.object(client, "get_merge_request_notes", AsyncMock()) as mock_notes,
        ):
            result = await client.enrich_merge_requests(
                batch, selector=_mr_selector(enrichWithCommits=True)
            )

        assert result[0]["__commits"] == [
            normalize_merge_request_commit(later),
            normalize_merge_request_commit(earlier),
        ]
        assert "__notes" not in result[0]
        mock_commits.assert_called_once_with(123, 2)
        mock_notes.assert_not_called()

    async def test_review_discussion_flag_attaches_raw_notes(
        self, client: GitLabClient
    ) -> None:
        batch = [_merge_request()]
        notes = [
            {
                "id": 1,
                "body": "requested changes",
                "created_at": "2026-09-09T18:03:03.070Z",
                "system": True,
                "author": {"id": 1001},
            },
            {
                "id": 2,
                "body": "approved this merge request",
                "created_at": "2026-09-09T18:49:31.754Z",
                "system": True,
                "author": {"id": 1001},
            },
        ]

        with (
            patch.object(
                client, "get_merge_request_commits", AsyncMock()
            ) as mock_commits,
            patch.object(
                client, "get_merge_request_notes", AsyncMock(return_value=notes)
            ) as mock_notes,
        ):
            result = await client.enrich_merge_requests(
                batch, selector=_mr_selector(enrichWithReviewDiscussion=True)
            )

        assert result[0]["__notes"] == notes
        assert "__comments" in result[0]
        mock_notes.assert_called_once_with(123, 2)
        mock_commits.assert_not_called()

    async def test_both_flags_fetch_concurrently_and_attach_raw_payloads(
        self, client: GitLabClient
    ) -> None:
        batch = [_merge_request()]
        commits = [
            {
                "id": "sha",
                "authored_date": "2026-09-09T18:25:11.000+00:00",
                "author_name": "Author",
            }
        ]
        notes = [
            {
                "body": "approved this merge request",
                "created_at": "2026-09-09T18:49:31.754Z",
                "system": True,
                "author": {"id": 1001},
            }
        ]

        with (
            patch.object(
                client, "get_merge_request_commits", AsyncMock(return_value=commits)
            ),
            patch.object(
                client, "get_merge_request_notes", AsyncMock(return_value=notes)
            ),
        ):
            result = await client.enrich_merge_requests(
                batch,
                selector=_mr_selector(
                    enrichWithCommits=True,
                    enrichWithReviewDiscussion=True,
                ),
            )

        assert result[0]["__commits"] == [normalize_merge_request_commit(commits[0])]
        assert result[0]["__notes"] == notes

    async def test_single_mr_fetch_failure_does_not_abort_batch(
        self, client: GitLabClient
    ) -> None:
        failing = _merge_request(mr_id=1, iid=1)
        succeeding = _merge_request(mr_id=2, iid=2)
        commits = [
            {
                "id": "sha",
                "authored_date": "2026-09-09T18:25:11.000+00:00",
                "author_name": "Author",
            }
        ]

        async def commits_side_effect(
            project_id: int, iid: int
        ) -> list[dict[str, Any]]:
            if iid == 1:
                raise RuntimeError("rate limited")
            return commits

        with patch.object(
            client, "get_merge_request_commits", side_effect=commits_side_effect
        ):
            result = await client.enrich_merge_requests(
                [failing, succeeding],
                selector=_mr_selector(enrichWithCommits=True),
            )

        assert result[0]["__commits"] is None
        assert result[1]["__commits"] == [normalize_merge_request_commit(commits[0])]

    async def test_head_detail_failure_does_not_skip_commits(
        self, client: GitLabClient
    ) -> None:
        batch = [{**_merge_request(), "state": "opened"}]
        commits = [
            {
                "id": "sha",
                "authored_date": "2026-09-09T18:25:11.000+00:00",
                "author_name": "Author",
            }
        ]

        with (
            patch.object(
                client,
                "_merge_head_detail_from_api",
                AsyncMock(side_effect=RuntimeError("timeout")),
            ),
            patch.object(
                client,
                "get_merge_request_commits",
                AsyncMock(return_value=commits),
            ) as mock_commits,
            patch.object(client, "get_merge_request_notes", AsyncMock()) as mock_notes,
        ):
            result = await client.enrich_merge_requests(
                batch,
                selector=_mr_selector(
                    enrichWithCommits=True,
                    enrichWithHeadChecks=True,
                ),
                resync=True,
            )

        assert result[0]["__commits"] == [normalize_merge_request_commit(commits[0])]
        mock_commits.assert_awaited_once()
        mock_notes.assert_not_called()

    async def test_notes_failure_does_not_drop_commits(
        self, client: GitLabClient
    ) -> None:
        batch = [_merge_request()]
        commits = [
            {
                "id": "sha",
                "authored_date": "2026-09-09T18:25:11.000+00:00",
                "author_name": "Author",
            }
        ]

        with (
            patch.object(
                client, "get_merge_request_commits", AsyncMock(return_value=commits)
            ),
            patch.object(
                client,
                "get_merge_request_notes",
                AsyncMock(side_effect=RuntimeError("forbidden")),
            ),
        ):
            result = await client.enrich_merge_requests(
                batch,
                selector=_mr_selector(
                    enrichWithCommits=True,
                    enrichWithReviewDiscussion=True,
                ),
            )

        assert result[0]["__commits"] == [normalize_merge_request_commit(commits[0])]
        assert "__notes" not in result[0]
        assert "__comments" not in result[0]

    async def test_missing_project_or_iid_skips_without_api_calls(
        self, client: GitLabClient
    ) -> None:
        batch = [{"id": 9, "title": "broken"}]

        with (
            patch.object(
                client, "get_merge_request_commits", AsyncMock()
            ) as mock_commits,
            patch.object(client, "get_merge_request_notes", AsyncMock()) as mock_notes,
        ):
            result = await client.enrich_merge_requests(
                batch,
                selector=_mr_selector(
                    enrichWithCommits=True,
                    enrichWithReviewDiscussion=True,
                ),
            )

        assert "__commits" not in result[0]
        assert "__notes" not in result[0]
        assert "__comments" not in result[0]
        mock_commits.assert_not_called()
        mock_notes.assert_not_called()

    async def test_review_discussion_failure_leaves_notes_and_comments_unset(
        self, client: GitLabClient
    ) -> None:
        batch = [_merge_request()]

        with patch.object(
            client,
            "get_merge_request_notes",
            AsyncMock(side_effect=RuntimeError("forbidden")),
        ):
            result = await client.enrich_merge_requests(
                batch, selector=_mr_selector(enrichWithReviewDiscussion=True)
            )

        assert "__notes" not in result[0]
        assert "__comments" not in result[0]

    async def test_get_merge_request_applies_enrichment_flags(
        self, client: GitLabClient
    ) -> None:
        fetched = _merge_request()
        enriched = {**fetched, "__notes": [], "__comments": []}
        with (
            patch.object(
                client.rest,
                "send_api_request",
                AsyncMock(return_value=fetched),
            ) as mock_api,
            patch.object(
                client,
                "enrich_merge_requests",
                AsyncMock(return_value=[enriched]),
            ) as mock_enrich,
        ):
            selector = _mr_selector(enrichWithReviewDiscussion=True)
            result = await client.get_merge_request(123, 2, selector=selector)

        assert result == enriched
        mock_api.assert_awaited_once()
        mock_enrich.assert_awaited_once_with(
            [fetched],
            selector=selector,
            max_concurrent=1,
            resync=False,
        )

    async def test_get_merge_request_skips_enrichment_when_flags_off(
        self, client: GitLabClient
    ) -> None:
        fetched = _merge_request()
        with (
            patch.object(
                client.rest,
                "send_api_request",
                AsyncMock(return_value=fetched),
            ),
            patch.object(client, "enrich_merge_requests", AsyncMock()) as mock_enrich,
        ):
            result = await client.get_merge_request(123, 2, selector=_mr_selector())

        assert result == fetched
        mock_enrich.assert_not_called()


@pytest.mark.asyncio
async def test_get_pipeline_jobs_and_bridges_paginates_both_endpoints() -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")
    pages = {
        "pipelines/42/jobs": [
            [{"name": "unit", "status": "success"}],
            [{"name": "lint", "status": "success"}],
        ],
        "pipelines/42/bridges": [[{"name": "downstream", "status": "success"}]],
    }

    def paginated(
        project: str, resource: str, params: dict[str, Any] | None = None
    ) -> AsyncGenerator[Any, None]:
        return async_mock_generator(pages[resource])

    # Act
    with patch.object(
        client.rest, "get_paginated_project_resource", side_effect=paginated
    ) as mock_paginated:
        result = await client.get_pipeline_jobs_and_bridges(123, 42)

    # Assert
    assert result == [
        GitlabPipelineJob(name="unit", status="success"),
        GitlabPipelineJob(name="lint", status="success"),
        GitlabPipelineJob(name="downstream", status="success"),
    ]
    params_by_path = {
        call.args[1]: call.kwargs["params"] for call in mock_paginated.call_args_list
    }
    assert params_by_path == {
        "pipelines/42/jobs": {
            "scope[]": [
                "canceled",
                "canceling",
                "created",
                "failed",
                "manual",
                "pending",
                "preparing",
                "running",
                "scheduled",
                "waiting_for_callback",
                "waiting_for_resource",
            ]
        },
        "pipelines/42/bridges": None,
    }


@pytest.mark.asyncio
async def test_get_pipeline_jobs_and_bridges_keeps_jobs_when_bridges_fail() -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")

    async def failing_bridges() -> AsyncGenerator[Any, None]:
        raise RuntimeError("forbidden")
        yield

    def paginated(
        project: str, resource: str, params: dict[str, Any] | None = None
    ) -> AsyncGenerator[Any, None]:
        if resource == "pipelines/42/bridges":
            return failing_bridges()
        return async_mock_generator([[{"name": "unit", "status": "failed"}]])

    # Act
    with patch.object(
        client.rest, "get_paginated_project_resource", side_effect=paginated
    ):
        result = await client.get_pipeline_jobs_and_bridges(123, 42)

    # Assert
    assert result == [GitlabPipelineJob(name="unit", status="failed")]


@pytest.mark.asyncio
async def test_get_pipeline_jobs_and_bridges_raises_when_jobs_fail() -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")

    async def failing_jobs() -> AsyncGenerator[Any, None]:
        raise RuntimeError("forbidden")
        yield

    def paginated(
        project: str, resource: str, params: dict[str, Any] | None = None
    ) -> AsyncGenerator[Any, None]:
        if resource == "pipelines/42/jobs":
            return failing_jobs()
        return async_mock_generator([[{"name": "downstream", "status": "failed"}]])

    # Act + Assert
    with (
        patch.object(
            client.rest, "get_paginated_project_resource", side_effect=paginated
        ),
        pytest.raises(RuntimeError, match="forbidden"),
    ):
        await client.get_pipeline_jobs_and_bridges(123, 42)


@pytest.mark.asyncio
async def test_head_checks_on_resync_name_failing_jobs_of_head_pipeline() -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")
    batch = [{**_merge_request(), "state": "opened"}]
    detail = {"head_pipeline": {"id": 42, "project_id": 456, "status": "failed"}}
    jobs = [
        GitlabPipelineJob(name="unit-tests", status="failed"),
        GitlabPipelineJob(name="build", status="success"),
    ]

    with (
        patch.object(
            client.rest, "send_api_request", AsyncMock(return_value=detail)
        ) as mock_detail,
        patch.object(
            client,
            "get_pipeline_jobs_and_bridges",
            AsyncMock(return_value=jobs),
        ) as mock_jobs,
    ):
        # Act
        result = await client.enrich_merge_requests(
            batch,
            selector=_mr_selector(enrichWithHeadChecks=True),
            resync=True,
        )

    # Assert
    mock_detail.assert_awaited_once_with("GET", "projects/123/merge_requests/2")
    mock_jobs.assert_awaited_once_with(456, 42)
    assert result[0]["__checksSummary"] == {
        "checks_status": "failure",
        "required_checks_failing": ["unit-tests"],
        "required_checks_pending": [],
        "pipeline_id": 42,
        "pipeline_status": "failed",
    }


@pytest.mark.asyncio
async def test_head_checks_skip_jobs_fetch_for_successful_pipeline() -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")
    batch = [
        {
            **_merge_request(),
            "head_pipeline": {"id": 42, "project_id": 123, "status": "success"},
        }
    ]

    with patch.object(
        client, "get_pipeline_jobs_and_bridges", AsyncMock()
    ) as mock_jobs:
        # Act
        result = await client.enrich_merge_requests(
            batch, selector=_mr_selector(enrichWithHeadChecks=True)
        )

    # Assert
    mock_jobs.assert_not_called()
    assert result[0]["__checksSummary"]["checks_status"] == "success"


@pytest.mark.asyncio
async def test_head_checks_without_head_pipeline_report_none() -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")
    batch = [{**_merge_request(), "state": "merged"}]

    with (
        patch.object(client.rest, "send_api_request", AsyncMock()) as mock_detail,
        patch.object(client, "get_pipeline_jobs_and_bridges", AsyncMock()) as mock_jobs,
    ):
        # Act
        result = await client.enrich_merge_requests(
            batch,
            selector=_mr_selector(enrichWithHeadChecks=True),
            resync=True,
        )

    # Assert
    mock_detail.assert_not_called()
    mock_jobs.assert_not_called()
    assert result[0]["__checksSummary"]["checks_status"] == "none"


@pytest.mark.asyncio
async def test_head_checks_jobs_failure_keeps_pipeline_status() -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")
    batch = [
        {
            **_merge_request(),
            "head_pipeline": {"id": 42, "project_id": 123, "status": "running"},
        }
    ]

    with patch.object(
        client,
        "get_pipeline_jobs_and_bridges",
        AsyncMock(side_effect=RuntimeError("forbidden")),
    ) as mock_jobs:
        # Act
        result = await client.enrich_merge_requests(
            batch, selector=_mr_selector(enrichWithHeadChecks=True)
        )

    # Assert
    mock_jobs.assert_awaited_once_with(123, 42)
    assert result[0]["__checksSummary"]["checks_status"] == "pending"
    assert result[0]["__checksSummary"]["required_checks_failing"] is None
    assert result[0]["__checksSummary"]["required_checks_pending"] is None


@pytest.mark.asyncio
async def test_get_merge_request_keeps_job_names_from_enrichment() -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")
    fetched = {
        **_merge_request(),
        "head_pipeline": {"id": 42, "project_id": 123, "status": "failed"},
    }
    jobs = [GitlabPipelineJob(name="unit-tests", status="failed")]

    with (
        patch.object(client.rest, "send_api_request", AsyncMock(return_value=fetched)),
        patch.object(
            client, "get_pipeline_jobs_and_bridges", AsyncMock(return_value=jobs)
        ),
    ):
        # Act
        result = await client.get_merge_request(
            123, 2, selector=_mr_selector(enrichWithHeadChecks=True)
        )

    # Assert
    assert result["__checksSummary"]["required_checks_failing"] == ["unit-tests"]


@pytest.mark.asyncio
async def test_head_checks_run_concurrently_with_commits() -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")
    batch = [_merge_request()]
    commits_started = asyncio.Event()

    async def head_checks(*args: Any, **kwargs: Any) -> list[GitlabPipelineJob]:
        await commits_started.wait()
        return []

    async def commits(project_id: int, iid: int) -> list[dict[str, Any]]:
        commits_started.set()
        return []

    with (
        patch.object(client, "_get_head_checks_jobs", side_effect=head_checks),
        patch.object(client, "get_merge_request_commits", side_effect=commits),
    ):
        # Act
        result = await asyncio.wait_for(
            client.enrich_merge_requests(
                batch,
                selector=_mr_selector(
                    enrichWithCommits=True, enrichWithHeadChecks=True
                ),
            ),
            timeout=1,
        )

    # Assert
    assert result[0]["__commits"] == []


@pytest.mark.asyncio
async def test_head_checks_failure_does_not_drop_commits() -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")
    batch = [
        {
            **_merge_request(),
            "head_pipeline": {"id": 42, "project_id": 123, "status": "failed"},
        }
    ]
    commits = [
        {
            "id": "sha",
            "authored_date": "2026-09-09T18:25:11.000+00:00",
            "author_name": "Author",
        }
    ]

    with (
        patch.object(
            client,
            "_get_head_checks_jobs",
            AsyncMock(side_effect=RuntimeError("boom")),
        ),
        patch.object(
            client, "get_merge_request_commits", AsyncMock(return_value=commits)
        ),
    ):
        # Act
        result = await client.enrich_merge_requests(
            batch,
            selector=_mr_selector(enrichWithCommits=True, enrichWithHeadChecks=True),
        )

    # Assert
    assert result[0]["__commits"] == [normalize_merge_request_commit(commits[0])]
    assert result[0]["__checksSummary"]["checks_status"] == "failure"
    assert result[0]["__checksSummary"]["required_checks_failing"] is None


def _review_note(note_id: int, body: str, created_at: str) -> dict[str, Any]:
    return {
        "id": note_id,
        "body": body,
        "system": True,
        "created_at": created_at,
        "author": {"username": "dana"},
    }


@pytest.mark.asyncio
async def test_get_merge_request_approvals_parses_response() -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")
    response = {
        "approved": False,
        "approvals_required": 2,
        "approvals_left": 1,
        "approved_by": [
            {"user": {"username": "root"}, "approved_at": "2016-06-09T01:45:21.720Z"}
        ],
    }

    with patch.object(
        client.rest, "send_api_request", AsyncMock(return_value=response)
    ) as mock_api:
        # Act
        result = await client.get_merge_request_approvals(123, 2)

    # Assert
    mock_api.assert_awaited_once_with("GET", "projects/123/merge_requests/2/approvals")
    assert result is not None
    assert result.approvals_required == 2
    assert len(result.approved_by) == 1


@pytest.mark.asyncio
async def test_get_merge_request_approvals_returns_none_when_inaccessible() -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")

    with patch.object(client.rest, "send_api_request", AsyncMock(return_value={})):
        # Act
        result = await client.get_merge_request_approvals(123, 2)

    # Assert
    assert result is None


@pytest.mark.asyncio
async def test_get_merge_request_diff_versions_paginates_fully() -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")
    pages = [
        [{"id": 2, "head_commit_sha": "new", "created_at": "2026-09-09T18:10:00Z"}],
        [{"id": 1, "head_commit_sha": "old", "created_at": "2026-09-09T18:00:00Z"}],
    ]

    with patch.object(
        client.rest,
        "get_paginated_project_resource",
        return_value=async_mock_generator(pages),
    ) as mock_paginated:
        # Act
        result = await client.get_merge_request_diff_versions(123, 2)

    # Assert
    assert [version.head_commit_sha for version in result] == ["new", "old"]
    mock_paginated.assert_called_once_with("123", "merge_requests/2/versions")


@pytest.mark.asyncio
async def test_review_summary_approved_without_pending_requests_skips_versions() -> (
    None
):
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")
    approvals = GitlabMergeRequestApprovals.parse_obj(
        {"approved": True, "approvals_required": 1, "approved_by": [{"user": {}}]}
    )

    with (
        patch.object(client, "get_merge_request_notes", AsyncMock(return_value=[])),
        patch.object(
            client, "get_merge_request_approvals", AsyncMock(return_value=approvals)
        ) as mock_approvals,
        patch.object(
            client, "get_merge_request_diff_versions", AsyncMock()
        ) as mock_versions,
    ):
        # Act
        result = await client.enrich_merge_requests(
            [_merge_request()],
            selector=_mr_selector(enrichWithReviewDiscussion=True),
        )

    # Assert
    mock_approvals.assert_awaited_once_with(123, 2)
    mock_versions.assert_not_called()
    assert result[0]["__reviewSummary"] == {
        "review_status": "approved",
        "last_changes_requested_at": None,
    }


@pytest.mark.parametrize(
    ("head_pushed_at", "expected_status"),
    [
        pytest.param("2026-09-09T18:00:00Z", "changes_requested", id="push-before"),
        pytest.param("2026-09-09T18:30:00Z", "review_required", id="push-after"),
    ],
)
@pytest.mark.asyncio
async def test_review_summary_compares_change_request_with_head_push(
    head_pushed_at: str, expected_status: str
) -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")
    merge_request = {**_merge_request(), "sha": "head"}
    notes = [_review_note(1, "requested changes", "2026-09-09T18:15:00.000Z")]
    versions = [
        GitlabMergeRequestDiffVersion.parse_obj(
            {"head_commit_sha": "older", "created_at": "2026-09-09T17:00:00Z"}
        ),
        GitlabMergeRequestDiffVersion.parse_obj(
            {"head_commit_sha": "head", "created_at": head_pushed_at}
        ),
    ]

    with (
        patch.object(client, "get_merge_request_notes", AsyncMock(return_value=notes)),
        patch.object(
            client, "get_merge_request_approvals", AsyncMock(return_value=None)
        ),
        patch.object(
            client,
            "get_merge_request_diff_versions",
            AsyncMock(return_value=versions),
        ) as mock_versions,
    ):
        # Act
        result = await client.enrich_merge_requests(
            [merge_request],
            selector=_mr_selector(enrichWithReviewDiscussion=True),
        )

    # Assert
    mock_versions.assert_awaited_once_with(123, 2)
    assert result[0]["__reviewSummary"] == {
        "review_status": expected_status,
        "last_changes_requested_at": "2026-09-09T18:15:00+00:00",
    }


@pytest.mark.asyncio
async def test_review_summary_versions_failure_keeps_change_request() -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")
    notes = [_review_note(1, "requested changes", "2026-09-09T18:15:00.000Z")]

    with (
        patch.object(client, "get_merge_request_notes", AsyncMock(return_value=notes)),
        patch.object(
            client, "get_merge_request_approvals", AsyncMock(return_value=None)
        ),
        patch.object(
            client,
            "get_merge_request_diff_versions",
            AsyncMock(side_effect=RuntimeError("timeout")),
        ),
    ):
        # Act
        result = await client.enrich_merge_requests(
            [{**_merge_request(), "sha": "head"}],
            selector=_mr_selector(enrichWithReviewDiscussion=True),
        )

    # Assert
    assert result[0]["__reviewSummary"]["review_status"] == "changes_requested"


@pytest.mark.asyncio
async def test_review_summary_unknown_when_notes_fail() -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")
    approvals = GitlabMergeRequestApprovals.parse_obj({"approved": True})

    with (
        patch.object(
            client,
            "get_merge_request_notes",
            AsyncMock(side_effect=RuntimeError("forbidden")),
        ),
        patch.object(
            client, "get_merge_request_approvals", AsyncMock(return_value=approvals)
        ),
    ):
        # Act
        result = await client.enrich_merge_requests(
            [_merge_request()],
            selector=_mr_selector(enrichWithReviewDiscussion=True),
        )

    # Assert
    assert result[0]["__reviewSummary"] == {
        "review_status": "unknown",
        "last_changes_requested_at": None,
    }


@pytest.mark.asyncio
async def test_review_summary_approvals_failure_is_unknown_without_requests() -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")

    with (
        patch.object(client, "get_merge_request_notes", AsyncMock(return_value=[])),
        patch.object(
            client,
            "get_merge_request_approvals",
            AsyncMock(side_effect=RuntimeError("rate limited")),
        ),
    ):
        # Act
        result = await client.enrich_merge_requests(
            [_merge_request()],
            selector=_mr_selector(enrichWithReviewDiscussion=True),
        )

    # Assert
    assert result[0]["__notes"] == []
    assert result[0]["__reviewSummary"]["review_status"] == "unknown"


@pytest.mark.asyncio
async def test_review_summary_not_attached_without_review_discussion() -> None:
    # Arrange
    client = GitLabClient("https://gitlab.example.com", "test-token")

    with (
        patch.object(client, "get_merge_request_commits", AsyncMock(return_value=[])),
        patch.object(client, "get_merge_request_approvals", AsyncMock()) as mock_appr,
    ):
        # Act
        result = await client.enrich_merge_requests(
            [_merge_request()], selector=_mr_selector(enrichWithCommits=True)
        )

    # Assert
    mock_appr.assert_not_called()
    assert "__reviewSummary" not in result[0]
