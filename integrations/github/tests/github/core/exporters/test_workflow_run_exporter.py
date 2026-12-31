import asyncio
import importlib
import re
from datetime import datetime, UTC
from typing import Any
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch
import httpx
import pytest
from github.clients.http.rest_client import GithubRestClient
from github.core.exporters.workflow_runs_exporter import (
    RestWorkflowRunExporter,
    build_workflow_run_params,
)
from github.core.options import (
    ListWorkflowRunOptions,
    SingleWorkflowRunOptions,
)
from integration import GithubWorkflowRunSelector
from port_ocean.context.event import event_context
from port_ocean.context.ocean import ocean
from port_ocean.context.resource import resource_context

TEST_DATA: dict[str, Any] = {
    "total_count": 1,
    "workflow_runs": [
        {
            "id": 30433642,
            "name": "Build",
            "node_id": "MDEyOldvcmtmbG93IFJ1bjI2OTI4OQ==",
            "path": ".github/workflows/build.yml@main",
            "run_number": 562,
            "display_title": "Update README.md",
            "status": "queued",
            "workflow_id": 159038,
            "url": "https://api.github.com/repos/octo-org/octo-repo/actions/runs/30433642",
            "repository": {
                "id": 1296269,
                "name": "Hello-World",
                "full_name": "octocat/Hello-World",
            },
        }
    ],
}


@pytest.mark.asyncio
async def test_single_resource(rest_client: GithubRestClient) -> None:
    exporter = RestWorkflowRunExporter(rest_client)
    options: SingleWorkflowRunOptions = {
        "organization": "test-org",
        "repo_name": "test",
        "run_id": "12343",
    }

    # Create an async mock to return the test repos
    async def mock_request(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return TEST_DATA["workflow_runs"][0]

    with patch.object(
        rest_client, "send_api_request", side_effect=mock_request
    ) as mock_request:
        async with event_context("test_event"):
            wf = await exporter.get_resource(options)
            assert wf == {
                **TEST_DATA["workflow_runs"][0],
                "__repository": "test",
                "__organization": "test-org",
            }
            mock_request.assert_called_with(
                f"{rest_client.base_url}/repos/test-org/{options['repo_name']}/actions/runs/{options['run_id']}"
            )


@pytest.mark.asyncio
async def test_get_paginated_resources(rest_client: GithubRestClient) -> None:
    options: ListWorkflowRunOptions = {
        "organization": "test-org",
        "repo_name": "test",
        "max_runs": 100,
        "workflow_id": 159038,
    }
    exporter = RestWorkflowRunExporter(rest_client)

    # Create an async mock to return the test repos
    async def mock_paginated_request(
        *args: Any, **kwargs: Any
    ) -> AsyncGenerator[dict[str, Any], None]:
        yield TEST_DATA

    with patch.object(
        rest_client, "send_paginated_request", side_effect=mock_paginated_request
    ) as mock_request:
        async with event_context("test_event"):
            wf: list[list[dict[str, Any]]] = [
                batch async for batch in exporter.get_paginated_resources(options)
            ]

            assert len(wf) == 1
            assert len(wf[0]) == 1
            assert wf[0] == [
                {
                    **TEST_DATA["workflow_runs"][0],
                    "__repository": "test",
                    "__organization": "test-org",
                }
            ]

        mock_request.assert_called_once_with(
            f"{rest_client.base_url}/repos/test-org/{options['repo_name']}/actions/workflows/159038/runs",
            {},
        )


@pytest.mark.asyncio
async def test_get_paginated_resources_with_filters(
    rest_client: GithubRestClient,
) -> None:
    options: ListWorkflowRunOptions = {
        "organization": "test-org",
        "repo_name": "test",
        "max_runs": 100,
        "workflow_id": 159038,
        "status": "in_progress",
        "created": ">=2024-01-01T00:00:00Z",
    }
    exporter = RestWorkflowRunExporter(rest_client)

    async def mock_paginated_request(
        *args: Any, **kwargs: Any
    ) -> AsyncGenerator[dict[str, Any], None]:
        yield TEST_DATA

    with patch.object(
        rest_client, "send_paginated_request", side_effect=mock_paginated_request
    ) as mock_request:
        async with event_context("test_event"):
            [batch async for batch in exporter.get_paginated_resources(options)]

        mock_request.assert_called_once_with(
            f"{rest_client.base_url}/repos/test-org/{options['repo_name']}/actions/workflows/159038/runs",
            {"status": "in_progress", "created": ">=2024-01-01T00:00:00Z"},
        )


@pytest.mark.asyncio
async def test_get_paginated_resources_with_incremental_cursor(
    rest_client: GithubRestClient,
) -> None:
    cursor = datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC)
    options: ListWorkflowRunOptions = {
        "organization": "test-org",
        "repo_name": "test",
        "max_runs": None,
        "workflow_id": 159038,
        "created": f">={cursor.strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "incremental_active": True,
    }
    exporter = RestWorkflowRunExporter(rest_client)

    async def mock_paginated_request(
        *args: Any, **kwargs: Any
    ) -> AsyncGenerator[dict[str, Any], None]:
        yield TEST_DATA
        yield TEST_DATA

    with patch.object(
        rest_client, "send_paginated_request", side_effect=mock_paginated_request
    ) as mock_request:
        async with event_context("test_event"):
            batches = [
                batch async for batch in exporter.get_paginated_resources(options)
            ]

        assert len(batches) == 2
        mock_request.assert_called_once_with(
            f"{rest_client.base_url}/repos/test-org/{options['repo_name']}/actions/workflows/159038/runs",
            {"created": ">=2026-06-01T12:00:00Z"},
        )


JOBS_DATA: dict[str, Any] = {
    "total_count": 2,
    "jobs": [
        {"id": 1, "run_id": 30433642, "name": "Agent review", "conclusion": "success"},
        {"id": 2, "run_id": 30433642, "name": "lint", "conclusion": "skipped"},
    ],
}
RUNS_URL = "/repos/test-org/test/actions/workflows/159038/runs"
JOBS_URL = "/repos/test-org/test/actions/runs/30433642/jobs"


@pytest.mark.asyncio
async def test_get_paginated_resources_with_jobs(rest_client: GithubRestClient) -> None:
    options: ListWorkflowRunOptions = {
        "organization": "test-org",
        "repo_name": "test",
        "max_runs": 100,
        "workflow_id": 159038,
        "include_jobs": True,
    }
    exporter = RestWorkflowRunExporter(rest_client)

    async def mock_paginated_request(
        url: str, *args: Any, **kwargs: Any
    ) -> AsyncGenerator[dict[str, Any], None]:
        yield JOBS_DATA if url.endswith("/jobs") else TEST_DATA

    with patch.object(
        rest_client, "send_paginated_request", side_effect=mock_paginated_request
    ) as mock_request:
        async with event_context("test_event"):
            batches = [
                batch async for batch in exporter.get_paginated_resources(options)
            ]

    assert batches == [
        [
            {
                **TEST_DATA["workflow_runs"][0],
                "__repository": "test",
                "__organization": "test-org",
                "__jobs": JOBS_DATA["jobs"],
            }
        ]
    ]
    assert [call.args[0] for call in mock_request.call_args_list] == [
        f"{rest_client.base_url}{RUNS_URL}",
        f"{rest_client.base_url}{JOBS_URL}",
    ]
    assert mock_request.call_args_list[0].args[1] == {}
    assert mock_request.call_args_list[1].kwargs == {"ignore_default_errors": False}


@pytest.mark.asyncio
async def test_failed_jobs_fetch_keeps_the_run_without_jobs(
    rest_client: GithubRestClient,
) -> None:
    options: ListWorkflowRunOptions = {
        "organization": "test-org",
        "repo_name": "test",
        "max_runs": 100,
        "workflow_id": 159038,
        "include_jobs": True,
    }
    exporter = RestWorkflowRunExporter(rest_client)

    async def mock_paginated_request(
        url: str, *args: Any, **kwargs: Any
    ) -> AsyncGenerator[dict[str, Any], None]:
        if url.endswith("/jobs"):
            raise httpx.HTTPStatusError(
                "forbidden",
                request=httpx.Request("GET", url),
                response=httpx.Response(403, request=httpx.Request("GET", url)),
            )
        yield TEST_DATA

    with patch.object(
        rest_client, "send_paginated_request", side_effect=mock_paginated_request
    ) as mock_request:
        async with event_context("test_event"):
            batches = [
                batch async for batch in exporter.get_paginated_resources(options)
            ]

    assert batches == [
        [
            {
                **TEST_DATA["workflow_runs"][0],
                "__repository": "test",
                "__organization": "test-org",
            }
        ]
    ]
    assert (
        mock_request.call_args_list[-1].args[0] == f"{rest_client.base_url}{JOBS_URL}"
    )


@pytest.mark.asyncio
async def test_single_resource_with_jobs(rest_client: GithubRestClient) -> None:
    exporter = RestWorkflowRunExporter(rest_client)
    options: SingleWorkflowRunOptions = {
        "organization": "test-org",
        "repo_name": "test",
        "run_id": "30433642",
        "include_jobs": True,
    }

    async def mock_request(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return TEST_DATA["workflow_runs"][0]

    async def mock_paginated_request(
        *args: Any, **kwargs: Any
    ) -> AsyncGenerator[dict[str, Any], None]:
        yield JOBS_DATA

    with (
        patch.object(rest_client, "send_api_request", side_effect=mock_request),
        patch.object(
            rest_client, "send_paginated_request", side_effect=mock_paginated_request
        ) as mock_paginated,
    ):
        async with event_context("test_event"):
            workflow_run = await exporter.get_resource(options)

    assert workflow_run is not None
    assert workflow_run["__jobs"] == JOBS_DATA["jobs"]
    mock_paginated.assert_called_once_with(
        f"{rest_client.base_url}{JOBS_URL}", ignore_default_errors=False
    )


def test_build_workflow_run_params_with_none_values() -> None:
    """Covers the main.py path where status/created are always passed
    but may be None when the selector has no filter set."""
    options: ListWorkflowRunOptions = {
        "organization": "org",
        "repo_name": "repo",
        "workflow_id": 1,
        "max_runs": 100,
        "status": None,
        "created": None,
    }
    assert build_workflow_run_params(options) == {}


def test_build_workflow_run_params_empty() -> None:
    options: ListWorkflowRunOptions = {
        "organization": "org",
        "repo_name": "repo",
        "workflow_id": 1,
        "max_runs": 100,
    }
    assert build_workflow_run_params(options) == {}


def test_build_workflow_run_params_with_filters() -> None:
    options: ListWorkflowRunOptions = {
        "organization": "org",
        "repo_name": "repo",
        "workflow_id": 1,
        "max_runs": 100,
        "status": "completed",
        "created": ">=2024-01-01T00:00:00Z",
    }
    assert build_workflow_run_params(options) == {
        "status": "completed",
        "created": ">=2024-01-01T00:00:00Z",
    }


def test_workflow_run_selector_created_after_none() -> None:
    selector = GithubWorkflowRunSelector(query=".")
    assert selector.created_after is None


def test_workflow_run_selector_created_after_format() -> None:
    selector = GithubWorkflowRunSelector(query=".", since=30)
    result = selector.created_after
    assert result is not None
    assert re.match(r"^>=\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", result)


def test_workflow_run_selector_since_date() -> None:
    selector = GithubWorkflowRunSelector(query=".", since_date="2024-01-01")
    assert selector.created_after == ">=2024-01-01"


def test_workflow_run_selector_since_takes_precedence_over_since_date() -> None:
    selector = GithubWorkflowRunSelector(query=".", since=30, since_date="2024-01-01")
    result = selector.created_after
    assert result is not None
    assert re.match(r"^>=\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", result)


@pytest.fixture
def github_main(mock_ocean_context: None) -> Any:
    with (
        patch.object(
            ocean.app.integration,
            "on_start",
            side_effect=lambda function: function,
        ),
        patch.object(
            ocean.app.integration,
            "on_resync",
            side_effect=lambda function, _: function,
        ),
        patch.object(
            ocean.app.integration,
            "on_incremental_resync",
            side_effect=lambda function, _: function,
        ),
    ):
        return importlib.import_module("main")


async def _aiter(*pages: Any) -> AsyncGenerator[Any, None]:
    for page in pages:
        yield page


@pytest.mark.asyncio
async def test_resync_workflow_runs_fetches_runs_for_every_workflow_page(
    github_main: Any,
) -> None:
    org_exporter = MagicMock()
    org_exporter.get_paginated_resources.return_value = _aiter(
        [{"login": "test-org", "type": "Organization"}]
    )
    repo_exporter = MagicMock()
    repo_exporter.get_paginated_resources.return_value = _aiter([{"name": "repo"}])
    workflow_exporter = MagicMock()
    workflow_exporter.get_paginated_resources.return_value = _aiter(
        [{"id": 1}, {"id": 2}], [{"id": 3}]
    )
    run_exporter = MagicMock()
    run_exporter.get_paginated_resources.side_effect = lambda options: _aiter(
        [{"workflow_id": options["workflow_id"]}]
    )

    with (
        patch.object(github_main, "create_github_client", return_value=MagicMock()),
        patch.object(
            github_main,
            "get_auth_provider",
            return_value=MagicMock(
                list_authenticators=AsyncMock(return_value=[MagicMock()])
            ),
        ),
        patch.object(
            github_main, "RestOrganizationExporter", return_value=org_exporter
        ),
        patch.object(github_main, "RestRepositoryExporter", return_value=repo_exporter),
        patch.object(
            github_main, "RestWorkflowExporter", return_value=workflow_exporter
        ),
        patch.object(github_main, "RestWorkflowRunExporter", return_value=run_exporter),
    ):
        async with event_context("test_event") as event:
            event.port_app_config = MagicMock(repository_type="all")
            async with resource_context(
                MagicMock(
                    kind="workflow-run",
                    selector=MagicMock(statuses=None, created_after=None),
                )
            ):
                batches = [
                    batch
                    async for batch in github_main.resync_workflow_runs("workflow-run")
                ]

    assert sorted(run["workflow_id"] for batch in batches for run in batch) == [1, 2, 3]


AGENT_WORKFLOW = """
on: workflow_dispatch
jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: anthropics/claude-code-action@v1
"""

PLAIN_WORKFLOW = """
on: workflow_dispatch
jobs:
  release:
    runs-on: ubuntu-latest
    steps:
      - run: npm publish
"""


def _run(run_id: int, path: str) -> dict[str, Any]:
    return {
        "id": run_id,
        "path": path,
        "head_sha": "abc",
        "repository": {"full_name": "org/repo"},
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (AGENT_WORKFLOW, ["org/repo/.github/workflows/ci.yml"]),
        (PLAIN_WORKFLOW, []),
    ],
)
async def test_attach_ci_agents_reads_each_file_once(
    rest_client: GithubRestClient, content: str, expected: list[str]
) -> None:
    exporter = RestWorkflowRunExporter(rest_client)
    with patch.object(
        exporter._ci_agent_exporter,
        "_read_text",
        new_callable=AsyncMock,
        return_value=content,
    ) as read_text:
        runs = await asyncio.gather(
            *(
                exporter._attach_ci_agents(
                    _run(run_id, ".github/workflows/ci.yml@main"), "org", "repo"
                )
                for run_id in (1, 2)
            )
        )

    assert [run["__ci_agent_external_ids"] for run in runs] == [expected, expected]
    read_text.assert_awaited_once_with("org", "repo", "abc", ".github/workflows/ci.yml")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "outcome", [{"return_value": None}, {"side_effect": httpx.ConnectError("x")}]
)
async def test_attach_ci_agents_leaves_run_untagged_when_unreadable(
    rest_client: GithubRestClient, outcome: dict[str, Any]
) -> None:
    exporter = RestWorkflowRunExporter(rest_client)
    run = _run(1, ".github/workflows/ci.yml")
    with patch.object(
        exporter._ci_agent_exporter,
        "_read_text",
        new_callable=AsyncMock,
        **outcome,
    ):
        assert await exporter._attach_ci_agents(run, "org", "repo") == run


@pytest.mark.asyncio
async def test_attach_ci_agents_retries_after_a_failed_read(
    rest_client: GithubRestClient,
) -> None:
    exporter = RestWorkflowRunExporter(rest_client)
    run = _run(1, ".github/workflows/ci.yml")
    with patch.object(
        exporter._ci_agent_exporter,
        "_read_text",
        new_callable=AsyncMock,
        side_effect=[httpx.ConnectError("x"), PLAIN_WORKFLOW],
    ):
        assert await exporter._attach_ci_agents(run, "org", "repo") == run
        retried = await exporter._attach_ci_agents(run, "org", "repo")

    assert retried["__ci_agent_external_ids"] == []


@pytest.mark.asyncio
async def test_attach_ci_agents_leaves_reusable_workflow_caller_untagged(
    rest_client: GithubRestClient,
) -> None:
    exporter = RestWorkflowRunExporter(rest_client)
    run = _run(1, ".github/workflows/ci.yml")
    caller = "on: push\njobs:\n  call:\n    uses: org/shared/.github/workflows/agent.yml@main\n"
    with patch.object(
        exporter._ci_agent_exporter,
        "_read_text",
        new_callable=AsyncMock,
        return_value=caller,
    ):
        assert await exporter._attach_ci_agents(run, "org", "repo") == run


@pytest.mark.asyncio
async def test_attach_ci_agents_skips_pull_request_target(
    rest_client: GithubRestClient,
) -> None:
    exporter = RestWorkflowRunExporter(rest_client)
    run = {**_run(1, ".github/workflows/ci.yml"), "event": "pull_request_target"}
    with patch.object(
        exporter._ci_agent_exporter, "_read_text", new_callable=AsyncMock
    ) as read_text:
        assert await exporter._attach_ci_agents(run, "org", "repo") == run

    read_text.assert_not_awaited()
