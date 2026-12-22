from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from port_ocean.core.models import (
    WorkflowIntegrationActionConfig,
    WorkflowNodeRun,
    WorkflowNodeRunStatus,
)
from port_ocean.exceptions.execution_manager import (
    ActionExecutionError,
    InvalidActionParametersError,
)

from cursor_cloud_agents.actions.cancel_agent.executor import (
    AGENT_CANCELLED_STATUS_LABEL,
    CANCEL_FAILED_STATUS_LABEL,
    TRACKED_RUN_CANCELLED_STATUS_LABEL,
    CancelAgentExecutor,
)

_EXECUTOR_MODULE = "cursor_cloud_agents.actions.cancel_agent.executor"


def make_run(
    execution_properties: dict[str, Any],
    *,
    run_id: str = "port-run-1",
) -> WorkflowNodeRun:
    return WorkflowNodeRun(
        id=run_id,
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="test-installation-id",
            integrationProvider="cursor-cloud-agents",
            integrationInvocationType="cancel_agent",
            integrationActionExecutionProperties=execution_properties,
        ),
        output={},
    )


def build_executor(client: MagicMock) -> CancelAgentExecutor:
    client.get_console_host.return_value = "https://cursor.com"
    with patch(
        "cursor_cloud_agents.actions.abstract_executor.create_cursor_agents_client",
        return_value=client,
    ):
        return CancelAgentExecutor()


def mock_port_client_no_tracked_runs() -> MagicMock:
    mock_port_client = MagicMock()
    mock_port_client.post_run_log = AsyncMock()
    mock_port_client.report_run_completed = AsyncMock()
    mock_port_client.find_run_by_external_id = AsyncMock(return_value=None)
    return mock_port_client


@pytest.mark.asyncio
async def test_cancel_agent_requires_agent_id() -> None:
    executor = build_executor(MagicMock())
    run = MagicMock()
    run.execution_properties = {}

    with pytest.raises(InvalidActionParametersError, match="agentId"):
        await executor.execute(run)


@pytest.mark.asyncio
@pytest.mark.parametrize("agent_id", ["", 123])
async def test_cancel_agent_rejects_invalid_agent_id(agent_id: Any) -> None:
    client = MagicMock()
    client.send_api_request = AsyncMock()
    executor = build_executor(client)

    with pytest.raises(InvalidActionParametersError, match="agentId"):
        await executor.execute(make_run({"agentId": agent_id}))

    client.send_api_request.assert_not_called()


@pytest.mark.asyncio
async def test_cancel_agent_partition_key_is_agent_id() -> None:
    executor = build_executor(MagicMock())
    assert await executor._get_partition_key(make_run({"agentId": "bc-1"})) == "bc-1"


@pytest.mark.asyncio
async def test_cancel_agent_v1_cancels_latest_run() -> None:
    client = MagicMock()
    client.send_api_request = AsyncMock(
        side_effect=[
            {"latestRunId": "run-1"},
            {"id": "run-1"},
            {"id": "bc-1", "status": "IDLE"},
            {"id": "run-1", "status": "CANCELLED", "agentId": "bc-1"},
        ]
    )
    executor = build_executor(client)
    mock_port_client = mock_port_client_no_tracked_runs()

    run = make_run({"agentId": "bc-1"})
    with (
        patch(f"{_EXECUTOR_MODULE}.ocean") as mock_ocean,
        patch.object(executor, "register_entity", new_callable=AsyncMock) as register,
    ):
        mock_ocean.port_client = mock_port_client
        await executor.execute(run)

    cancel_call = client.send_api_request.await_args_list[1]
    assert cancel_call.args[:2] == (
        "POST",
        "/v1/agents/bc-1/runs/run-1/cancel",
    )
    assert cancel_call.kwargs.get("json_body") == {}
    mock_port_client.report_run_completed.assert_awaited_once()
    assert (
        mock_port_client.report_run_completed.call_args.kwargs["status_label"]
        == AGENT_CANCELLED_STATUS_LABEL
    )
    assert run.output == {
        "agentId": "bc-1",
        "runId": "run-1",
        "agentUrl": "https://cursor.com/agents/bc-1",
    }
    assert register.await_count == 2


@pytest.mark.asyncio
async def test_cancel_agent_v1_uses_explicit_run_id() -> None:
    client = MagicMock()
    client.send_api_request = AsyncMock(
        side_effect=[
            {"id": "run-9"},
            {"id": "bc-1"},
            {"id": "run-9", "agentId": "bc-1"},
        ]
    )
    executor = build_executor(client)
    mock_port_client = mock_port_client_no_tracked_runs()

    with (
        patch(f"{_EXECUTOR_MODULE}.ocean") as mock_ocean,
        patch.object(executor, "register_entity", new_callable=AsyncMock),
    ):
        mock_ocean.port_client = mock_port_client
        await executor.execute(make_run({"agentId": "bc-1", "runId": "run-9"}))

    call = client.send_api_request.await_args_list[0]
    assert call.args[:2] == ("POST", "/v1/agents/bc-1/runs/run-9/cancel")
    assert call.kwargs.get("json_body") == {}


@pytest.mark.asyncio
async def test_cancel_agent_v1_maps_409() -> None:
    client = MagicMock()
    client.send_api_request = AsyncMock(
        side_effect=httpx.HTTPStatusError(
            "conflict",
            request=httpx.Request(
                "POST",
                "https://api.cursor.com/v1/agents/bc-1/runs/run-1/cancel",
            ),
            response=httpx.Response(409, request=httpx.Request("POST", "url")),
        )
    )
    executor = build_executor(client)
    mock_port_client = MagicMock()
    mock_port_client.post_run_log = AsyncMock()

    with patch(f"{_EXECUTOR_MODULE}.ocean") as mock_ocean:
        mock_ocean.port_client = mock_port_client
        with pytest.raises(ActionExecutionError) as exc_info:
            await executor.execute(make_run({"agentId": "bc-1", "runId": "run-1"}))

    assert exc_info.value.status_label == CANCEL_FAILED_STATUS_LABEL


@pytest.mark.asyncio
async def test_cancel_agent_v0_stops_running_agent() -> None:
    client = MagicMock()
    client.send_api_request = AsyncMock(
        side_effect=[
            {"id": "bc-1"},
            {"id": "bc-1", "status": "IDLE"},
        ]
    )
    executor = build_executor(client)
    mock_port_client = mock_port_client_no_tracked_runs()

    run = make_run({"agentId": "bc-1", "apiVersion": "v0"})
    with (
        patch(f"{_EXECUTOR_MODULE}.ocean") as mock_ocean,
        patch.object(executor, "register_entity", new_callable=AsyncMock),
    ):
        mock_ocean.port_client = mock_port_client
        await executor.execute(run)

    stop_call = client.send_api_request.await_args_list[0]
    assert stop_call.args[:2] == ("POST", "/v0/agents/bc-1/stop")
    assert stop_call.kwargs.get("json_body") == {}
    assert run.output == {
        "agentId": "bc-1",
        "agentUrl": "https://cursor.com/agents/bc-1",
    }


@pytest.mark.asyncio
async def test_cancel_agent_completes_tracked_run_by_cursor_run_id() -> None:
    client = MagicMock()
    client.send_api_request = AsyncMock(
        side_effect=[
            {"id": "run-1"},
            {"id": "bc-1", "status": "IDLE"},
            {"id": "run-1", "status": "CANCELLED", "agentId": "bc-1"},
        ]
    )
    executor = build_executor(client)
    mock_port_client = mock_port_client_no_tracked_runs()

    tracked = make_run({"agentId": "bc-1"}, run_id="tracked-port-run")
    tracked.output = {"agentId": "bc-1", "runId": "run-1"}

    async def find_by_external_id(external_id: str) -> WorkflowNodeRun | None:
        if external_id == "run-1":
            return tracked
        return None

    mock_port_client.find_run_by_external_id = AsyncMock(
        side_effect=find_by_external_id
    )
    mock_port_client.is_run_in_progress = MagicMock(return_value=True)

    cancel_run = make_run(
        {"agentId": "bc-1", "runId": "run-1"}, run_id="cancel-port-run"
    )
    with (
        patch(f"{_EXECUTOR_MODULE}.ocean") as mock_ocean,
        patch.object(executor, "register_entity", new_callable=AsyncMock),
    ):
        mock_ocean.port_client = mock_port_client
        await executor.execute(cancel_run)

    assert mock_port_client.report_run_completed.await_count == 2
    tracked_call, cancel_call = mock_port_client.report_run_completed.await_args_list
    assert tracked_call.args[0].id == "tracked-port-run"
    assert tracked_call.args[1] is False
    assert tracked_call.kwargs["status_label"] == TRACKED_RUN_CANCELLED_STATUS_LABEL
    assert tracked.output["status"] == "CANCELLED"
    assert cancel_call.args[0].id == "cancel-port-run"
    assert cancel_call.args[1] is True


@pytest.mark.asyncio
async def test_cancel_agent_completes_tracked_create_run_by_agent_id_on_v0_stop() -> (
    None
):
    client = MagicMock()
    client.send_api_request = AsyncMock(
        side_effect=[
            {"id": "bc-1"},
            {"id": "bc-1", "status": "IDLE"},
        ]
    )
    executor = build_executor(client)
    mock_port_client = mock_port_client_no_tracked_runs()

    tracked = make_run({"agentId": "bc-1"}, run_id="create-port-run")
    tracked.output = {"agentId": "bc-1"}

    async def find_by_external_id(external_id: str) -> WorkflowNodeRun | None:
        if external_id == "bc-1":
            return tracked
        return None

    mock_port_client.find_run_by_external_id = AsyncMock(
        side_effect=find_by_external_id
    )
    mock_port_client.is_run_in_progress = MagicMock(return_value=True)

    cancel_run = make_run(
        {"agentId": "bc-1", "apiVersion": "v0"}, run_id="cancel-port-run"
    )
    with (
        patch(f"{_EXECUTOR_MODULE}.ocean") as mock_ocean,
        patch.object(executor, "register_entity", new_callable=AsyncMock),
    ):
        mock_ocean.port_client = mock_port_client
        await executor.execute(cancel_run)

    assert mock_port_client.report_run_completed.await_count == 2
    tracked_call = mock_port_client.report_run_completed.await_args_list[0]
    assert tracked_call.args[0].id == "create-port-run"
    assert tracked_call.args[1] is False


@pytest.mark.asyncio
async def test_cancel_agent_succeeds_when_tracked_run_lookup_fails() -> None:
    client = MagicMock()
    client.send_api_request = AsyncMock(
        side_effect=[
            {"id": "run-1"},
            {"id": "bc-1"},
            {"id": "run-1", "agentId": "bc-1"},
        ]
    )
    executor = build_executor(client)
    mock_port_client = mock_port_client_no_tracked_runs()
    mock_port_client.find_run_by_external_id = AsyncMock(
        side_effect=RuntimeError("Port API down")
    )

    with (
        patch(f"{_EXECUTOR_MODULE}.ocean") as mock_ocean,
        patch.object(executor, "register_entity", new_callable=AsyncMock),
    ):
        mock_ocean.port_client = mock_port_client
        await executor.execute(make_run({"agentId": "bc-1", "runId": "run-1"}))

    mock_port_client.report_run_completed.assert_awaited_once()
    assert (
        mock_port_client.report_run_completed.call_args.kwargs["status_label"]
        == AGENT_CANCELLED_STATUS_LABEL
    )
