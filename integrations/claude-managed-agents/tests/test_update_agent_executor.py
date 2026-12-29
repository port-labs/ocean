from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from port_ocean.exceptions.execution_manager import InvalidActionParametersError
from claude_managed_agents.actions.update_agent_executor import (
    AGENT_UPDATED_STATUS_LABEL,
    UpdateAgentExecutor,
)
from port_ocean.core.models import ActionRun, WorkflowNodeRun
from port_ocean.exceptions.execution_manager import ActionExecutionError


from tests.action_test_helpers import (
    build_executor,
    build_mock_ocean,
    mock_event_context,
    sdk_agent,
    update_agent_run,
)


@pytest.mark.asyncio
async def test_update_agent_executor_updates_and_completes() -> None:
    client_mock = MagicMock()
    client_mock.get_agent = AsyncMock(return_value=sdk_agent(version=3))
    client_mock.update_agent = AsyncMock(return_value=sdk_agent(version=4))
    executor = build_executor(UpdateAgentExecutor, client_mock)

    run = update_agent_run()
    mock_ocean = build_mock_ocean()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    with (
        patch("claude_managed_agents.actions.update_agent_executor.ocean", mock_ocean),
        patch("claude_managed_agents.actions.abstract_executor.ocean", mock_ocean),
        patch(
            "claude_managed_agents.actions.abstract_executor.event_context",
            mock_event_context,
        ),
    ):
        await executor.execute(run)

    client_mock.get_agent.assert_awaited_once_with("agent_1")
    client_mock.update_agent.assert_awaited_once_with(
        "agent_1",
        version=3,
        payload={"name": "new-name"},
    )
    mock_ocean.register_raw.assert_awaited_once()
    mock_ocean.port_client.report_run_completed.assert_awaited_once_with(
        run, True, "Updated agent agent_1", status_label=AGENT_UPDATED_STATUS_LABEL
    )


@pytest.mark.asyncio
async def test_update_agent_executor_sets_agent_id_output_for_workflow_nodes() -> None:
    client_mock = MagicMock()
    client_mock.get_agent = AsyncMock(return_value=sdk_agent(version=1))
    client_mock.update_agent = AsyncMock(return_value=sdk_agent())
    executor = build_executor(UpdateAgentExecutor, client_mock)

    run = MagicMock(spec=WorkflowNodeRun)
    run.id = "run_1"
    run.output = {}
    run.execution_properties = {"agentId": "agent_1", "name": "n"}

    mock_ocean = build_mock_ocean()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    with (
        patch("claude_managed_agents.actions.update_agent_executor.ocean", mock_ocean),
        patch("claude_managed_agents.actions.abstract_executor.ocean", mock_ocean),
        patch(
            "claude_managed_agents.actions.abstract_executor.event_context",
            mock_event_context,
        ),
    ):
        await executor.execute(run)

    assert run.output == {"agentId": "agent_1"}


@pytest.mark.asyncio
async def test_update_agent_executor_skips_output_for_classic_action_runs() -> None:
    """Classic self-service action runs have no structured output field, so the
    executor must not touch `.output` on them (it doesn't exist on `ActionRun`)."""
    client_mock = MagicMock()
    client_mock.get_agent = AsyncMock(return_value=sdk_agent(version=1))
    client_mock.update_agent = AsyncMock(return_value=sdk_agent())
    executor = build_executor(UpdateAgentExecutor, client_mock)

    run = MagicMock(spec=ActionRun)
    run.id = "run_1"
    run.execution_properties = {"agentId": "agent_1", "name": "n"}

    mock_ocean = build_mock_ocean()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    with (
        patch("claude_managed_agents.actions.update_agent_executor.ocean", mock_ocean),
        patch("claude_managed_agents.actions.abstract_executor.ocean", mock_ocean),
        patch(
            "claude_managed_agents.actions.abstract_executor.event_context",
            mock_event_context,
        ),
    ):
        await executor.execute(run)

    mock_ocean.port_client.report_run_completed.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_agent_executor_requires_at_least_one_update_field() -> None:
    executor = build_executor(UpdateAgentExecutor, MagicMock())
    run = MagicMock()
    run.execution_properties = {"agentId": "agent_1"}
    with pytest.raises(InvalidActionParametersError, match="at least one"):
        await executor.execute(run)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "properties",
    [{"enablePortMcp": True}, {"config": {}}],
)
async def test_update_agent_executor_rejects_updates_with_empty_payload(
    properties: dict[str, Any],
) -> None:
    executor = build_executor(UpdateAgentExecutor, MagicMock())
    run = MagicMock()
    run.execution_properties = {"agentId": "agent_1", **properties}
    with pytest.raises(InvalidActionParametersError, match="at least one"):
        await executor.execute(run)


@pytest.mark.asyncio
async def test_update_agent_executor_requires_agent_id() -> None:
    executor = build_executor(UpdateAgentExecutor, MagicMock())
    run = MagicMock()
    run.execution_properties = {"name": "n"}
    with pytest.raises(InvalidActionParametersError):
        await executor.execute(run)


@pytest.mark.asyncio
async def test_update_agent_executor_raises_on_get_agent_failure() -> None:
    client_mock = MagicMock()
    client_mock.get_agent = AsyncMock(side_effect=RuntimeError("not found"))
    executor = build_executor(UpdateAgentExecutor, client_mock)

    mock_ocean = build_mock_ocean()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    with (
        patch("claude_managed_agents.actions.update_agent_executor.ocean", mock_ocean),
        patch("claude_managed_agents.actions.abstract_executor.ocean", mock_ocean),
        patch(
            "claude_managed_agents.actions.abstract_executor.event_context",
            mock_event_context,
        ),
    ):
        with pytest.raises(ActionExecutionError, match="not found"):
            await executor.execute(update_agent_run())

    client_mock.update_agent.assert_not_called()
    mock_ocean.register_raw.assert_not_awaited()
    mock_ocean.port_client.report_run_completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_agent_executor_raises_on_invalid_version() -> None:
    client_mock = MagicMock()
    client_mock.get_agent = AsyncMock(return_value=sdk_agent(version=None))
    executor = build_executor(UpdateAgentExecutor, client_mock)

    mock_ocean = build_mock_ocean()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    with (
        patch("claude_managed_agents.actions.update_agent_executor.ocean", mock_ocean),
        patch("claude_managed_agents.actions.abstract_executor.ocean", mock_ocean),
        patch(
            "claude_managed_agents.actions.abstract_executor.event_context",
            mock_event_context,
        ),
    ):
        with pytest.raises(ActionExecutionError, match="unexpected version"):
            await executor.execute(update_agent_run())

    client_mock.update_agent.assert_not_called()
    mock_ocean.register_raw.assert_not_awaited()
    mock_ocean.port_client.report_run_completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_agent_executor_raises_on_update_failure() -> None:
    client_mock = MagicMock()
    client_mock.get_agent = AsyncMock(return_value=sdk_agent(version=2))
    client_mock.update_agent = AsyncMock(side_effect=RuntimeError("conflict"))
    executor = build_executor(UpdateAgentExecutor, client_mock)

    mock_ocean = build_mock_ocean()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    with (
        patch("claude_managed_agents.actions.update_agent_executor.ocean", mock_ocean),
        patch("claude_managed_agents.actions.abstract_executor.ocean", mock_ocean),
        patch(
            "claude_managed_agents.actions.abstract_executor.event_context",
            mock_event_context,
        ),
    ):
        with pytest.raises(ActionExecutionError, match="conflict"):
            await executor.execute(update_agent_run())

    mock_ocean.register_raw.assert_not_awaited()
    mock_ocean.port_client.report_run_completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_agent_executor_ignores_legacy_enable_port_mcp() -> None:
    client_mock = MagicMock()
    client_mock.get_agent = AsyncMock(return_value=sdk_agent(version=1))
    client_mock.update_agent = AsyncMock(return_value=sdk_agent())
    executor = build_executor(UpdateAgentExecutor, client_mock)

    run = MagicMock()
    run.id = "run_1"
    run.execution_properties = {
        "agentId": "agent_1",
        "enablePortMcp": True,
        "config": {"description": "d"},
    }

    mock_ocean = build_mock_ocean()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    with (
        patch("claude_managed_agents.actions.update_agent_executor.ocean", mock_ocean),
        patch("claude_managed_agents.actions.abstract_executor.ocean", mock_ocean),
        patch(
            "claude_managed_agents.actions.abstract_executor.event_context",
            mock_event_context,
        ),
    ):
        await executor.execute(run)

    client_mock.update_agent.assert_awaited_once_with(
        "agent_1", version=1, payload={"description": "d"}
    )


@pytest.mark.asyncio
async def test_update_agent_executor_maps_system_prompt_to_system_field() -> None:
    """systemPrompt in execution properties must arrive as `system` in the API payload."""
    client_mock = MagicMock()
    client_mock.get_agent = AsyncMock(return_value=sdk_agent(version=1))
    client_mock.update_agent = AsyncMock(return_value=sdk_agent())
    executor = build_executor(UpdateAgentExecutor, client_mock)

    mock_ocean = build_mock_ocean()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    with (
        patch("claude_managed_agents.actions.update_agent_executor.ocean", mock_ocean),
        patch("claude_managed_agents.actions.abstract_executor.ocean", mock_ocean),
        patch(
            "claude_managed_agents.actions.abstract_executor.event_context",
            mock_event_context,
        ),
    ):
        await executor.execute(update_agent_run(name=None, systemPrompt="be helpful"))

    client_mock.update_agent.assert_awaited_once_with(
        "agent_1",
        version=1,
        payload={"system": "be helpful"},
    )


@pytest.mark.asyncio
async def test_update_agent_partition_key_is_agent_id() -> None:
    executor = build_executor(UpdateAgentExecutor, MagicMock())
    run = MagicMock()
    run.execution_properties = {"agentId": "agent_1"}
    assert await executor._get_partition_key(run) == "agent_1"
