from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from github.actions.cancel_workflow_run_executor import (
    CANCEL_REQUESTED_STATUS_LABEL,
    CANCELLING_STATUS_LABEL,
    NOT_CANCELLABLE_STATUS_LABEL,
    CancelWorkflowRunExecutor,
)
from github.actions.exceptions import CancelWorkflowRunError
from github.clients.http.rest_client import GithubRestClient
from port_ocean.core.models import (
    ActionRun,
    IntegrationActionInvocationPayload,
    RunStatus,
)
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

ACTION = "cancel_workflow_run"
SESSION_ID = "port-labs/ocean/12345"
CANCEL_URL = "https://api.github.com/repos/port-labs/ocean/actions/runs/12345/cancel"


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


def http_error(status_code: int, message: str) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", CANCEL_URL)
    response = httpx.Response(status_code, json={"message": message}, request=request)
    return httpx.HTTPStatusError(message, request=request, response=response)


@pytest.fixture
def mock_rest_client() -> MagicMock:
    client = MagicMock(spec=GithubRestClient)
    client.base_url = "https://api.github.com"
    client.make_request = AsyncMock(return_value=httpx.Response(202, json={}))
    client.rate_limiter = MagicMock()
    client.rate_limiter.is_close_to_rate_limit.return_value = False
    client.rate_limiter.seconds_until_rate_limit_reset.return_value = 0.0
    return client


@pytest.fixture
def create_client(mock_rest_client: MagicMock) -> Generator[AsyncMock, None, None]:
    factory = AsyncMock(return_value=mock_rest_client)
    with (
        patch(
            "github.actions.abstract_github_executor.create_github_client_for_org",
            new=factory,
        ),
        patch(
            "github.actions.abstract_github_executor.resolve_user_token",
            new=AsyncMock(return_value=None),
        ),
    ):
        yield factory


@pytest.fixture
def mock_port_client() -> Generator[MagicMock, None, None]:
    port_client = MagicMock()
    port_client.post_run_log = AsyncMock()
    port_client.report_run_completed = AsyncMock()
    with patch("github.actions.cancel_workflow_run_executor.ocean") as mock_ocean:
        mock_ocean.port_client = port_client
        yield port_client


@pytest.fixture
def executor(create_client: AsyncMock) -> CancelWorkflowRunExecutor:
    return CancelWorkflowRunExecutor()


class TestCancelWorkflowRunExecutor:
    def test_action_name(self, executor: CancelWorkflowRunExecutor) -> None:
        assert executor.ACTION_NAME == ACTION

    @pytest.mark.asyncio
    async def test_happy_path(
        self,
        executor: CancelWorkflowRunExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
        create_client: AsyncMock,
    ) -> None:
        run = make_run({"sessionId": SESSION_ID})

        await executor.execute(run)

        create_client.assert_awaited_once_with("port-labs")
        mock_rest_client.make_request.assert_awaited_once_with(
            CANCEL_URL, method="POST", ignore_default_errors=False
        )
        mock_port_client.post_run_log.assert_awaited_once_with(
            run,
            "Cancelling workflow run 12345 in port-labs/ocean",
            status_label=CANCELLING_STATUS_LABEL,
            should_raise=False,
        )
        mock_port_client.report_run_completed.assert_awaited_once_with(
            run,
            success=True,
            message="Cancellation requested for workflow run 12345 in port-labs/ocean",
            status_label=CANCEL_REQUESTED_STATUS_LABEL,
        )

    @pytest.mark.asyncio
    async def test_finished_run_cannot_be_cancelled(
        self,
        executor: CancelWorkflowRunExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        mock_rest_client.make_request.side_effect = http_error(
            409, "Cannot cancel a workflow run that is completed."
        )

        with pytest.raises(CancelWorkflowRunError) as error:
            await executor.execute(make_run({"sessionId": SESSION_ID}))

        assert error.value.status_label == NOT_CANCELLABLE_STATUS_LABEL
        assert str(error.value) == (
            "Could not cancel workflow run 12345 in port-labs/ocean: "
            "Cannot cancel a workflow run that is completed."
        )
        mock_port_client.report_run_completed.assert_not_called()

    @pytest.mark.asyncio
    async def test_missing_run_fails(
        self,
        executor: CancelWorkflowRunExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        mock_rest_client.make_request.side_effect = http_error(404, "Not Found")

        with pytest.raises(CancelWorkflowRunError) as error:
            await executor.execute(make_run({"sessionId": SESSION_ID}))

        assert error.value.status_label == "Cancel failed"
        assert str(error.value) == (
            "Could not cancel workflow run 12345 in port-labs/ocean: Not Found"
        )
        mock_port_client.report_run_completed.assert_not_called()

    @pytest.mark.asyncio
    async def test_rate_limit_uses_session_organization(
        self, executor: CancelWorkflowRunExecutor, create_client: AsyncMock
    ) -> None:
        run = make_run({"sessionId": SESSION_ID})

        assert await executor.is_close_to_rate_limit(run) is False
        assert await executor.get_remaining_seconds_until_rate_limit(run) == 0.0
        assert [c.args for c in create_client.await_args_list] == [
            ("port-labs",),
            ("port-labs",),
        ]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "session_id",
        [
            "port-labs/ocean",
            "port-labs/ocean/1/2",
            "port-labs/ocean/abc",
            "port-labs//1",
            "/ocean/1",
            "",
        ],
    )
    async def test_malformed_session_id_fails_before_any_call(
        self,
        executor: CancelWorkflowRunExecutor,
        mock_rest_client: MagicMock,
        create_client: AsyncMock,
        session_id: str,
    ) -> None:
        run = make_run({"sessionId": session_id})

        with pytest.raises(InvalidActionParametersError, match="sessionId must be"):
            await executor.is_close_to_rate_limit(run)
        with pytest.raises(InvalidActionParametersError, match="sessionId must be"):
            await executor.execute(run)

        create_client.assert_not_called()
        mock_rest_client.make_request.assert_not_called()

    @pytest.mark.asyncio
    async def test_missing_session_id_fails(
        self, executor: CancelWorkflowRunExecutor
    ) -> None:
        with pytest.raises(InvalidActionParametersError, match="sessionId"):
            await executor.execute(make_run({}))
