from typing import Any
from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from github.actions.create_issue_executor import CreateIssueExecutor
from github.actions.exceptions import CreateIssueError
from github.clients.http.rest_client import GithubRestClient
from port_ocean.exceptions.execution_manager import InvalidActionParametersError
from port_ocean.core.models import (
    ActionRun,
    IntegrationActionInvocationPayload,
    RunStatus,
    WorkflowIntegrationActionConfig,
    WorkflowNodeRun,
    WorkflowNodeRunStatus,
)

ACTION = "create_issue"

ISSUE_RESPONSE = {
    "number": 7,
    "id": 123456,
    "title": "Test issue",
    "html_url": "https://github.com/port-labs/ocean/issues/7",
    "state": "open",
}


def make_run(execution_properties: dict[str, Any]) -> ActionRun:
    return ActionRun(
        id="run-123",
        status=RunStatus.IN_PROGRESS,
        action=ActionRun.Action(identifier=ACTION),
        payload=IntegrationActionInvocationPayload(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationActionType=ACTION,
            integrationActionExecutionProperties=execution_properties,
        ),
    )


def make_workflow_run(execution_properties: dict[str, Any]) -> WorkflowNodeRun:
    return WorkflowNodeRun(
        id="run-456",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="github-ocean",
            integrationInvocationType=ACTION,
            integrationActionExecutionProperties=execution_properties,
        ),
    )


@pytest.fixture
def mock_rest_client() -> MagicMock:
    client = MagicMock(spec=GithubRestClient)
    client.base_url = "https://api.github.com"
    client.send_api_request = AsyncMock(return_value=ISSUE_RESPONSE)
    client.get_rate_limit_status = MagicMock(return_value=None)
    return client


@pytest.fixture
def mock_port_client() -> MagicMock:
    port_client = MagicMock()
    port_client.post_run_log = AsyncMock()
    port_client.report_run_completed = AsyncMock()
    return port_client


@pytest.fixture
def executor(
    mock_rest_client: MagicMock,
) -> Generator[CreateIssueExecutor, None, None]:
    with patch(
        "github.actions.abstract_github_executor.create_github_client_for_org",
        new=AsyncMock(return_value=mock_rest_client),
    ):
        yield CreateIssueExecutor()


class TestCreateIssueExecutor:
    @pytest.mark.asyncio
    async def test_happy_path(
        self,
        executor: CreateIssueExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run({"org": "port-labs", "repo": "ocean", "title": "Test issue"})

        with patch("github.actions.create_issue_executor.ocean") as mock_ocean:
            mock_ocean.port_client = mock_port_client
            await executor.execute(run)

        mock_rest_client.send_api_request.assert_awaited_once()
        call_kwargs = mock_rest_client.send_api_request.call_args
        assert "repos/port-labs/ocean/issues" in call_kwargs.args[0]
        assert call_kwargs.kwargs["method"] == "POST"
        assert call_kwargs.kwargs["json_data"] == {"title": "Test issue"}

        mock_port_client.report_run_completed.assert_awaited_once_with(
            run,
            success=True,
            message="Issue #7 created: https://github.com/port-labs/ocean/issues/7",
            status_label="Issue created",
        )

    @pytest.mark.asyncio
    async def test_sets_workflow_output(
        self,
        executor: CreateIssueExecutor,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_workflow_run(
            {"org": "port-labs", "repo": "ocean", "title": "Test issue"}
        )

        with patch("github.actions.create_issue_executor.ocean") as mock_ocean:
            mock_ocean.port_client = mock_port_client
            await executor.execute(run)

        assert run.output == {
            "issueNumber": 7,
            "issueId": "123456",
            "issueUrl": "https://github.com/port-labs/ocean/issues/7",
        }

    @pytest.mark.asyncio
    async def test_with_optional_fields(
        self,
        executor: CreateIssueExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run(
            {
                "org": "port-labs",
                "repo": "ocean",
                "title": "Test issue",
                "body": "Description",
                "labels": ["bug"],
                "assignees": ["user1"],
            }
        )

        with patch("github.actions.create_issue_executor.ocean") as mock_ocean:
            mock_ocean.port_client = mock_port_client
            await executor.execute(run)

        call_kwargs = mock_rest_client.send_api_request.call_args
        assert call_kwargs.kwargs["json_data"] == {
            "title": "Test issue",
            "body": "Description",
            "labels": ["bug"],
            "assignees": ["user1"],
        }

    @pytest.mark.asyncio
    async def test_missing_required_inputs(self, executor: CreateIssueExecutor) -> None:
        for missing in ["org", "repo", "title"]:
            props = {
                "org": "port-labs",
                "repo": "ocean",
                "title": "Test issue",
            }
            del props[missing]
            run = make_run(props)
            with pytest.raises(InvalidActionParametersError):
                with patch("github.actions.create_issue_executor.ocean"):
                    await executor.execute(run)

    @pytest.mark.asyncio
    async def test_http_error_raises(
        self,
        executor: CreateIssueExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run({"org": "port-labs", "repo": "ocean", "title": "Test issue"})

        request = httpx.Request(
            "POST", "https://api.github.com/repos/port-labs/ocean/issues"
        )
        response = httpx.Response(
            422, json={"message": "Validation Failed"}, request=request
        )
        mock_rest_client.send_api_request.side_effect = httpx.HTTPStatusError(
            "422", request=request, response=response
        )

        with pytest.raises(CreateIssueError, match="Validation Failed"):
            with patch("github.actions.create_issue_executor.ocean") as mock_ocean:
                mock_ocean.port_client = mock_port_client
                await executor.execute(run)

    @pytest.mark.asyncio
    async def test_incomplete_response(
        self,
        executor: CreateIssueExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run({"org": "port-labs", "repo": "ocean", "title": "Test issue"})
        mock_rest_client.send_api_request.return_value = {}

        with pytest.raises(CreateIssueError, match="incomplete response"):
            with patch("github.actions.create_issue_executor.ocean") as mock_ocean:
                mock_ocean.port_client = mock_port_client
                await executor.execute(run)

    @pytest.mark.asyncio
    async def test_partition_key(self, executor: CreateIssueExecutor) -> None:
        run = make_run({"org": "port-labs", "repo": "ocean", "title": "Test issue"})
        assert await executor._get_partition_key(run) == "port-labs/ocean"

    @pytest.mark.asyncio
    async def test_partition_key_missing(self, executor: CreateIssueExecutor) -> None:
        run = make_run({"title": "Test issue"})
        assert await executor._get_partition_key(run) is None

    def test_action_name(self, executor: CreateIssueExecutor) -> None:
        assert executor.ACTION_NAME == ACTION
