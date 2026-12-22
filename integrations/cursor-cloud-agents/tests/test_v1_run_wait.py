from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from port_ocean.core.models import WorkflowNodeRun
from port_ocean.exceptions.execution_manager import ActionExecutionError

from cursor_cloud_agents.actions.cursor_models import V1AgentRun
from cursor_cloud_agents.actions.v1_run_wait import (
    MAX_POLL_ATTEMPTS,
    wait_for_v1_run_and_complete_port_run,
)


def test_v1_agent_run_status_is_terminal_recognizes_lifecycle() -> None:
    assert V1AgentRun(status="FINISHED").status_is_terminal() is True
    assert V1AgentRun(status="ERROR").status_is_terminal() is True
    assert V1AgentRun(status="RUNNING").status_is_terminal() is False
    assert (
        V1AgentRun(status="WAITING_FOR_BACKGROUND_WORK").status_is_terminal() is False
    )
    assert V1AgentRun(status="CREATING").status_is_terminal() is False
    assert V1AgentRun(status="FUTURE_IN_PROGRESS_STATUS").status_is_terminal() is False


@pytest.mark.asyncio
async def test_wait_for_v1_run_and_complete_port_run_reports_success() -> None:
    client_mock = MagicMock()
    client_mock.get_console_host.return_value = "https://cursor.com"
    client_mock.send_api_request = AsyncMock(
        side_effect=[
            {
                "id": "run-2",
                "agentId": "bc-1",
                "status": "FINISHED",
                "durationMs": 1200,
                "result": "Shipped it",
                "git": {
                    "branches": [
                        {
                            "repoUrl": "github.com/org/repo",
                            "branch": "cursor/shipped",
                            "prUrl": "https://github.com/org/repo/pull/1",
                        }
                    ]
                },
            },
            {"id": "bc-1", "status": "IDLE"},
        ]
    )
    executor = MagicMock()
    executor.client = client_mock
    executor.register_entity = AsyncMock()

    run = MagicMock(spec=WorkflowNodeRun)
    run.id = "port_run_1"
    run.output = {}

    mock_ocean = MagicMock()
    mock_ocean.port_client.post_run_log = AsyncMock()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    with patch("cursor_cloud_agents.actions.v1_run_wait.ocean", mock_ocean):
        await wait_for_v1_run_and_complete_port_run(
            executor,
            run,
            agent_id="bc-1",
            run_id="run-2",
            console_link="https://cursor.com/agents/bc-1",
        )

    mock_ocean.port_client.report_run_completed.assert_awaited_once_with(
        run,
        True,
        "Shipped it",
        status_label="Agent finished",
    )
    assert run.output["status"] == "FINISHED"
    assert run.output["runId"] == "run-2"
    assert run.output["result"] == "Shipped it"
    assert run.output["git"]["branches"][0]["prUrl"] == (
        "https://github.com/org/repo/pull/1"
    )


@pytest.mark.asyncio
async def test_wait_for_v1_run_and_complete_port_run_times_out() -> None:
    client_mock = MagicMock()
    client_mock.get_console_host.return_value = "https://cursor.com"
    client_mock.send_api_request = AsyncMock(
        return_value={"id": "run-2", "status": "RUNNING"}
    )
    executor = MagicMock()
    executor.client = client_mock
    executor.register_entity = AsyncMock()

    run = MagicMock(spec=WorkflowNodeRun)
    run.id = "port_run_1"
    run.output = {}

    mock_ocean = MagicMock()
    mock_ocean.port_client.post_run_log = AsyncMock()

    with (
        patch("cursor_cloud_agents.actions.v1_run_wait.ocean", mock_ocean),
        patch(
            "cursor_cloud_agents.actions.v1_run_wait.MAX_POLL_ATTEMPTS",
            2,
        ),
        patch(
            "cursor_cloud_agents.actions.v1_run_wait.asyncio.sleep",
            new_callable=AsyncMock,
        ),
    ):
        with pytest.raises(ActionExecutionError, match="Timed out"):
            await wait_for_v1_run_and_complete_port_run(
                executor,
                run,
                agent_id="bc-1",
                run_id="run-2",
            )

    assert client_mock.send_api_request.await_count == 2
    assert MAX_POLL_ATTEMPTS == 120
