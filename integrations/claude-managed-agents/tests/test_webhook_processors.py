from __future__ import annotations

from datetime import datetime, UTC
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from anthropic.types.beta.sessions.beta_managed_agents_agent_message_event import (
    BetaManagedAgentsAgentMessageEvent,
)
from anthropic.types.beta.sessions.beta_managed_agents_agent_tool_use_event import (
    BetaManagedAgentsAgentToolUseEvent,
)
from anthropic.types.beta.sessions.beta_managed_agents_billing_error import (
    BetaManagedAgentsBillingError,
)
from anthropic.types.beta.sessions.beta_managed_agents_model_rate_limited_error import (
    BetaManagedAgentsModelRateLimitedError,
)
from anthropic.types.beta.sessions.beta_managed_agents_retry_status_exhausted import (
    BetaManagedAgentsRetryStatusExhausted,
)
from anthropic.types.beta.sessions.beta_managed_agents_retry_status_retrying import (
    BetaManagedAgentsRetryStatusRetrying,
)
from anthropic.types.beta.sessions.beta_managed_agents_session_end_turn import (
    BetaManagedAgentsSessionEndTurn,
)
from anthropic.types.beta.sessions.beta_managed_agents_session_error_event import (
    BetaManagedAgentsSessionErrorEvent,
)
from anthropic.types.beta.sessions.beta_managed_agents_session_event import (
    BetaManagedAgentsSessionEvent,
)
from anthropic.types.beta.sessions.beta_managed_agents_session_retries_exhausted import (
    BetaManagedAgentsSessionRetriesExhausted,
)
from anthropic.types.beta.sessions.beta_managed_agents_session_status_idle_event import (
    BetaManagedAgentsSessionStatusIdleEvent,
)
from anthropic.types.beta.sessions.beta_managed_agents_text_block import (
    BetaManagedAgentsTextBlock,
)
from anthropic.types.beta.sessions.beta_managed_agents_user_message_event import (
    BetaManagedAgentsUserMessageEvent,
)
from port_ocean.core.handlers.webhook.abstract_webhook_processor import (
    WebhookProcessorType,
)
from port_ocean.core.handlers.webhook.webhook_event import WebhookEvent
from port_ocean.core.models import WorkflowNodeRun

from claude_managed_agents.actions.utils import build_external_id
from claude_managed_agents.actions.types import TriggerAgentSessionOutput
from claude_managed_agents.actions.utils import LIVE_LOGS_METADATA_KEY
from claude_managed_agents.webhook_processors.session_webhook_processor import (
    SessionWebhookProcessor,
)
from claude_managed_agents.webhook_processors.trigger_agent_webhook_processor import (
    _INTERACTION_EVENT_TYPES,
    SESSION_COMPLETED_STATUS_LABEL,
    SESSION_FAILED_STATUS_LABEL,
    TriggerAgentWebhookProcessor,
)
from claude_managed_agents.webhook_processors.agent_webhook_processor import (
    AgentWebhookProcessor,
)
from claude_managed_agents.webhook_processors.environment_webhook_processor import (
    EnvironmentWebhookProcessor,
)
from claude_managed_agents.webhook_processors.memory_store_webhook_processor import (
    MemoryStoreWebhookProcessor,
)
from claude_managed_agents.webhook_processors.vault_webhook_processor import (
    VaultWebhookProcessor,
)
from anthropic.types.beta import BetaManagedAgentsSessionUsageEvent
from anthropic.types.beta.beta_managed_agents_session_usage import (
    BetaManagedAgentsSessionUsage,
)
from anthropic.types.beta.sessions.beta_managed_agents_session_usage_snapshot import (
    BetaManagedAgentsSessionUsageSnapshot,
)


def _event(data: dict[str, Any]) -> WebhookEvent:
    return WebhookEvent(trace_id="trace", payload={"data": data}, headers={})


_SESSION_USAGE = BetaManagedAgentsSessionUsage.model_validate(
    {
        "input_tokens": 5000,
        "output_tokens": 3200,
        "list_cost": {"amount": "187", "currency": "USD"},
    }
)
_SESSION_URL = "https://platform.claude.com/workspaces/ws_1/sessions/s1"
_STANDARD_COMPLETION = {
    "url": _SESSION_URL,
    "inputTokens": 5000,
    "outputTokens": 3200,
    "costUsd": 1.87,
}


def sdk_session(
    *,
    session_id: str = "s1",
    status: str = "idle",
    usage: BetaManagedAgentsSessionUsage | None = _SESSION_USAGE,
) -> MagicMock:
    session = MagicMock()
    session.id = session_id
    session.status = status
    session.usage = usage
    session.to_dict = MagicMock(return_value={"id": session_id, "status": status})
    return session


def _stub_session_usage_client(client: MagicMock) -> None:
    client.get_session = AsyncMock(return_value=sdk_session())
    client.get_console_host = MagicMock(return_value="https://platform.claude.com")
    client.get_workspace_id = MagicMock(return_value=None)


# --- session ---


@pytest.mark.asyncio
async def test_session_should_process_and_kinds() -> None:
    processor = SessionWebhookProcessor(_event({"type": "session.idled", "id": "s1"}))
    assert await processor.should_process_event(processor.event) is True
    assert await processor.get_matching_kinds(processor.event) == ["session"]


@pytest.mark.asyncio
async def test_session_validate_payload() -> None:
    processor = SessionWebhookProcessor(_event({"type": "session.idled", "id": "s1"}))
    assert await processor.validate_payload({"data": {"type": "t", "id": "i"}}) is True
    assert await processor.validate_payload({"data": {}}) is False


@pytest.mark.asyncio
async def test_session_delete_event_returns_delete() -> None:
    payload = {"data": {"type": "session.deleted", "id": "s1"}}
    processor = SessionWebhookProcessor(_event(payload["data"]))
    results = await processor.handle_event(payload, None)
    assert results.deleted_raw_results == [{"id": "s1"}]
    assert results.updated_raw_results == []


@pytest.mark.asyncio
async def test_session_upsert_event_fetches_resource() -> None:
    payload = {"data": {"type": "session.running", "id": "s1"}}
    processor = SessionWebhookProcessor(_event(payload["data"]))
    client = MagicMock()
    client.get_session = AsyncMock(
        return_value=sdk_session(status="running", usage=None)
    )
    with patch(
        "claude_managed_agents.webhook_processors.session_webhook_processor.create_anthropic_client",
        return_value=client,
    ):
        results = await processor.handle_event(payload, None)
    assert results.updated_raw_results == [{"id": "s1", "status": "running"}]
    client.get_session.assert_awaited_once_with("s1")


# --- vault ---


@pytest.mark.asyncio
async def test_vault_should_not_process_credential_events() -> None:
    processor = VaultWebhookProcessor(
        _event({"type": "vault_credential.created", "id": "c1", "vault_id": "v1"})
    )
    assert await processor.should_process_event(processor.event) is False


@pytest.mark.asyncio
async def test_vault_delete_event_returns_delete() -> None:
    payload = {"data": {"type": "vault.deleted", "id": "v1"}}
    processor = VaultWebhookProcessor(_event(payload["data"]))
    results = await processor.handle_event(payload, None)
    assert results.deleted_raw_results == [{"id": "v1"}]


# --- agent ---


@pytest.mark.asyncio
async def test_agent_should_process_and_kinds() -> None:
    processor = AgentWebhookProcessor(_event({"type": "agent.updated", "id": "a1"}))
    assert await processor.should_process_event(processor.event) is True
    assert await processor.get_matching_kinds(processor.event) == ["agent"]


@pytest.mark.asyncio
async def test_agent_delete_event_returns_delete() -> None:
    payload = {"data": {"type": "agent.deleted", "id": "a1"}}
    processor = AgentWebhookProcessor(_event(payload["data"]))
    results = await processor.handle_event(payload, None)
    assert results.deleted_raw_results == [{"id": "a1"}]
    assert results.updated_raw_results == []


@pytest.mark.asyncio
async def test_agent_upsert_event_fetches_resource() -> None:
    payload = {"data": {"type": "agent.created", "id": "a1"}}
    processor = AgentWebhookProcessor(_event(payload["data"]))
    client = MagicMock()
    agent = MagicMock()
    agent.to_dict.return_value = {"id": "a1", "name": "bot"}
    client.get_agent = AsyncMock(return_value=agent)
    with patch(
        "claude_managed_agents.webhook_processors.agent_webhook_processor.create_anthropic_client",
        return_value=client,
    ):
        results = await processor.handle_event(payload, None)
    assert results.updated_raw_results == [{"id": "a1", "name": "bot"}]
    client.get_agent.assert_awaited_once_with("a1")
    agent.to_dict.assert_called_once_with(mode="json", warnings=False)


# --- environment ---


@pytest.mark.asyncio
async def test_environment_delete_event_returns_delete() -> None:
    payload = {"data": {"type": "environment.deleted", "id": "e1"}}
    processor = EnvironmentWebhookProcessor(_event(payload["data"]))
    results = await processor.handle_event(payload, None)
    assert results.deleted_raw_results == [{"id": "e1"}]


@pytest.mark.asyncio
async def test_environment_upsert_event_fetches_resource() -> None:
    payload = {"data": {"type": "environment.updated", "id": "e1"}}
    processor = EnvironmentWebhookProcessor(_event(payload["data"]))
    environment = MagicMock()
    environment.to_dict.return_value = {"id": "e1", "name": "env"}
    client = MagicMock()
    client.get_environment = AsyncMock(return_value=environment)
    with patch(
        "claude_managed_agents.webhook_processors.environment_webhook_processor.create_anthropic_client",
        return_value=client,
    ):
        results = await processor.handle_event(payload, None)
    assert results.updated_raw_results == [{"id": "e1", "name": "env"}]
    client.get_environment.assert_awaited_once_with("e1")


# --- memory store ---


@pytest.mark.asyncio
async def test_memory_store_should_process_and_kinds() -> None:
    processor = MemoryStoreWebhookProcessor(
        _event({"type": "memory_store.created", "id": "ms1"})
    )
    assert await processor.should_process_event(processor.event) is True
    assert await processor.get_matching_kinds(processor.event) == ["memory-store"]


@pytest.mark.asyncio
async def test_memory_store_delete_event_returns_delete() -> None:
    payload = {"data": {"type": "memory_store.deleted", "id": "ms1"}}
    processor = MemoryStoreWebhookProcessor(_event(payload["data"]))
    results = await processor.handle_event(payload, None)
    assert results.deleted_raw_results == [{"id": "ms1"}]


@pytest.mark.asyncio
async def test_memory_store_upsert_event_fetches_resource() -> None:
    payload = {"data": {"type": "memory_store.archived", "id": "ms1"}}
    processor = MemoryStoreWebhookProcessor(_event(payload["data"]))
    memory_store = MagicMock()
    memory_store.to_dict.return_value = {"id": "ms1", "name": "mem"}
    client = MagicMock()
    client.get_memory_store = AsyncMock(return_value=memory_store)
    with patch(
        "claude_managed_agents.webhook_processors.memory_store_webhook_processor.create_anthropic_client",
        return_value=client,
    ):
        results = await processor.handle_event(payload, None)
    assert results.updated_raw_results == [{"id": "ms1", "name": "mem"}]
    client.get_memory_store.assert_awaited_once_with("ms1")
    memory_store.to_dict.assert_called_once_with(mode="json", warnings=False)


# --- trigger agent (action) ---


@pytest.mark.asyncio
async def test_trigger_processor_type_is_action() -> None:
    processor = TriggerAgentWebhookProcessor(
        _event({"type": "session.idled", "id": "s1"})
    )
    assert processor.get_processor_type() == WebhookProcessorType.ACTION
    assert await processor.get_matching_kinds(processor.event) == []


@pytest.mark.asyncio
async def test_trigger_should_process_only_terminal_events() -> None:
    idled = TriggerAgentWebhookProcessor(_event({"type": "session.idled", "id": "s1"}))
    running = TriggerAgentWebhookProcessor(
        _event({"type": "session.running", "id": "s1"})
    )
    assert await idled.should_process_event(idled.event) is True
    assert await running.should_process_event(running.event) is False


def _wf_node_run(
    report_status: bool = True, *, session_id: str | None = None
) -> MagicMock:
    run = MagicMock(spec=WorkflowNodeRun)
    run.id = "run_1"
    run.output = {"sessionId": "s1", "userMessageEventId": _ANCHOR_ID}
    run.execution_properties = {"reportSessionStatus": report_status}
    if session_id is not None:
        run.execution_properties["sessionId"] = session_id
    return run


_TS = datetime(2026, 6, 15, 8, 58, tzinfo=UTC)
_WH_TS = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)
_ANCHOR_ID = "msg_anchor"


def _webhook_payload(
    session_id: str = "s1",
    event_type: str = "session.idled",
    created_at: datetime = _WH_TS,
) -> dict[str, Any]:
    return {
        "id": "wh_1",
        "type": "event",
        "created_at": created_at.isoformat().replace("+00:00", "Z"),
        "data": {
            "type": event_type,
            "id": session_id,
            "organization_id": "org_1",
            "workspace_id": "ws_1",
        },
    }


def _user_message(
    text: str,
    *,
    event_id: str = _ANCHOR_ID,
    processed_at: datetime = _TS,
) -> BetaManagedAgentsUserMessageEvent:
    return BetaManagedAgentsUserMessageEvent(
        id=event_id,
        type="user.message",
        processed_at=processed_at,
        content=[BetaManagedAgentsTextBlock(type="text", text=text)],
    )


def _agent_message(text: str) -> BetaManagedAgentsAgentMessageEvent:
    return BetaManagedAgentsAgentMessageEvent(
        id="e",
        type="agent.message",
        processed_at=_TS,
        content=[BetaManagedAgentsTextBlock(type="text", text=text)],
    )


def _tool_use(name: str) -> BetaManagedAgentsAgentToolUseEvent:
    return BetaManagedAgentsAgentToolUseEvent(
        id="e", type="agent.tool_use", name=name, input={}, processed_at=_TS
    )


def _session_usage_event(
    *,
    processed_at: datetime,
    usage: BetaManagedAgentsSessionUsage,
    event_id: str = "usage_1",
) -> BetaManagedAgentsSessionUsageEvent:
    return BetaManagedAgentsSessionUsageEvent(
        id=event_id,
        type="session.usage",
        processed_at=processed_at,
        usage=BetaManagedAgentsSessionUsageSnapshot(
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            list_cost=usage.list_cost,
            active_seconds=usage.active_seconds,
            cache_creation=usage.cache_creation,
            cache_read_input_tokens=usage.cache_read_input_tokens,
            server_tool_use=usage.server_tool_use,
        ),
    )


def _patch_session_events(
    anchor: BetaManagedAgentsUserMessageEvent,
    interaction_batches: list[list[BetaManagedAgentsSessionEvent]],
    *,
    prior_idle: BetaManagedAgentsSessionStatusIdleEvent | None = None,
    prior_usage: BetaManagedAgentsSessionUsageEvent | None = None,
    agent_message_batches: list[list[BetaManagedAgentsSessionEvent]] | None = None,
) -> Any:
    """Mock ``get_session_events`` for the anchor, prior-idle, and combined
    interaction-events (errors + idle + agent messages) calls. ``interaction_batches``
    and ``agent_message_batches`` are concatenated since the interaction is now
    fetched in a single combined call.
    """
    combined_batches = list(interaction_batches) + list(agent_message_batches or [])

    async def _gen(_session_id: str, **kwargs: Any) -> Any:
        if kwargs.get("types") == ["user.message"] and kwargs.get("order") == "desc":
            yield [anchor]
            return
        if (
            kwargs.get("types") == ["session.status_idle"]
            and kwargs.get("order") == "desc"
            and kwargs.get("created_at_lt") is not None
        ):
            if prior_idle is not None:
                yield [prior_idle]
            return
        if kwargs.get("types") == ["session.usage"] and kwargs.get("order") == "desc":
            if prior_usage is not None and kwargs.get("created_at_lt") is not None:
                yield [prior_usage]
            return
        if kwargs.get("types") == _INTERACTION_EVENT_TYPES:
            if prior_idle is not None:
                if kwargs.get("created_at_gt") == prior_idle.processed_at:
                    for batch in combined_batches:
                        yield batch
            elif (
                kwargs.get("created_at_gt") is None
                and kwargs.get("created_at_lte") is not None
            ):
                for batch in combined_batches:
                    yield batch
            return

    client = MagicMock()
    client.get_session_events = _gen
    _stub_session_usage_client(client)
    return patch(
        "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.create_anthropic_client",
        return_value=client,
    )


def _billing_error() -> BetaManagedAgentsSessionErrorEvent:
    return BetaManagedAgentsSessionErrorEvent(
        id="e",
        type="session.error",
        processed_at=_TS,
        error=BetaManagedAgentsBillingError(
            type="billing_error",
            message="Your credit balance is too low to access the Anthropic API.",
            retry_status=BetaManagedAgentsRetryStatusExhausted(type="exhausted"),
        ),
    )


def _rate_limited_retrying() -> BetaManagedAgentsSessionErrorEvent:
    return BetaManagedAgentsSessionErrorEvent(
        id="e",
        type="session.error",
        processed_at=_TS,
        error=BetaManagedAgentsModelRateLimitedError(
            type="model_rate_limited_error",
            message="Rate limited",
            retry_status=BetaManagedAgentsRetryStatusRetrying(type="retrying"),
        ),
    )


def _idle(stop_reason: Any) -> BetaManagedAgentsSessionStatusIdleEvent:
    return BetaManagedAgentsSessionStatusIdleEvent(
        id="e", type="session.status_idle", processed_at=_TS, stop_reason=stop_reason
    )


@pytest.mark.asyncio
async def test_trigger_reports_success_without_error_logs() -> None:
    anchor = _user_message("do the thing")
    payload = _webhook_payload()
    processor = TriggerAgentWebhookProcessor(_event(payload["data"]))

    run = _wf_node_run()
    mock_ocean = MagicMock()
    mock_ocean.port_client.find_run_by_external_id = AsyncMock(return_value=run)
    mock_ocean.port_client.is_run_in_progress = MagicMock(return_value=True)
    mock_ocean.port_client.post_run_logs = AsyncMock()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    batch: list[BetaManagedAgentsSessionEvent] = [
        _idle(BetaManagedAgentsSessionEndTurn(type="end_turn")),
    ]

    with (
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.ocean",
            mock_ocean,
        ),
        _patch_session_events(anchor, [batch]),
    ):
        await processor.handle_event(payload, None)

    mock_ocean.port_client.find_run_by_external_id.assert_awaited_once_with(
        build_external_id("s1", _ANCHOR_ID)
    )
    mock_ocean.port_client.post_run_logs.assert_not_awaited()
    mock_ocean.port_client.report_run_completed.assert_awaited_once()
    assert mock_ocean.port_client.report_run_completed.call_args.args[1] is True
    assert (
        mock_ocean.port_client.report_run_completed.call_args.kwargs["status_label"]
        == SESSION_COMPLETED_STATUS_LABEL
    )


@pytest.mark.asyncio
async def test_trigger_reports_relative_usage_against_prior_session_usage() -> None:
    """Continued sessions subtract the last session.usage before this turn."""
    anchor = _user_message("continue")
    payload = _webhook_payload()
    processor = TriggerAgentWebhookProcessor(_event(payload["data"]))

    run = _wf_node_run(session_id="s1")
    mock_ocean = MagicMock()
    mock_ocean.port_client.find_run_by_external_id = AsyncMock(return_value=run)
    mock_ocean.port_client.is_run_in_progress = MagicMock(return_value=True)
    mock_ocean.port_client.post_run_logs = AsyncMock()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    prior_idle = BetaManagedAgentsSessionStatusIdleEvent(
        id="idle_1",
        type="session.status_idle",
        processed_at=datetime(2026, 6, 15, 12, 0, 0, tzinfo=UTC),
        stop_reason=BetaManagedAgentsSessionEndTurn(type="end_turn"),
    )
    prior_usage = _session_usage_event(
        processed_at=datetime(2026, 6, 15, 12, 0, 0, tzinfo=UTC),
        usage=BetaManagedAgentsSessionUsage.model_validate(
            {
                "input_tokens": 2000,
                "output_tokens": 1000,
                "list_cost": {"amount": "50", "currency": "USD"},
            }
        ),
    )
    batch: list[BetaManagedAgentsSessionEvent] = [
        _idle(BetaManagedAgentsSessionEndTurn(type="end_turn")),
    ]

    with (
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.ocean",
            mock_ocean,
        ),
        _patch_session_events(
            anchor, [batch], prior_idle=prior_idle, prior_usage=prior_usage
        ),
    ):
        await processor.handle_event(payload, None)

    mock_ocean.port_client.report_run_completed.assert_awaited_once()
    assert run.output["inputTokens"] == 3000
    assert run.output["outputTokens"] == 2200
    assert run.output["costUsd"] == 1.37


@pytest.mark.asyncio
async def test_trigger_reports_response_on_success() -> None:
    anchor = _user_message("do the thing")
    payload = _webhook_payload()
    processor = TriggerAgentWebhookProcessor(_event(payload["data"]))

    run = _wf_node_run()
    mock_ocean = MagicMock()
    mock_ocean.port_client.find_run_by_external_id = AsyncMock(return_value=run)
    mock_ocean.port_client.is_run_in_progress = MagicMock(return_value=True)
    mock_ocean.port_client.post_run_logs = AsyncMock()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    batch: list[BetaManagedAgentsSessionEvent] = [
        _idle(BetaManagedAgentsSessionEndTurn(type="end_turn")),
    ]

    with (
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.ocean",
            mock_ocean,
        ),
        patch("claude_managed_agents.actions.utils.ocean", mock_ocean),
        _patch_session_events(
            anchor,
            [batch],
            agent_message_batches=[[_agent_message("All done.")]],
        ),
    ):
        await processor.handle_event(payload, None)

    mock_ocean.port_client.report_run_completed.assert_awaited_once_with(
        run, True, status_label=SESSION_COMPLETED_STATUS_LABEL
    )
    assert run.output == {
        "sessionId": "s1",
        "userMessageEventId": _ANCHOR_ID,
        "response": "All done.",
        **_STANDARD_COMPLETION,
    }


@pytest.mark.asyncio
async def test_trigger_reports_success_when_session_error_has_end_turn() -> None:
    """Exhausted session.error with end_turn idle is logged but still succeeds."""
    anchor = _user_message("hello")
    payload = _webhook_payload()
    processor = TriggerAgentWebhookProcessor(_event(payload["data"]))

    run = _wf_node_run()
    mock_ocean = MagicMock()
    mock_ocean.port_client.find_run_by_external_id = AsyncMock(return_value=run)
    mock_ocean.port_client.is_run_in_progress = MagicMock(return_value=True)
    mock_ocean.port_client.post_run_logs = AsyncMock()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    batch: list[BetaManagedAgentsSessionEvent] = [
        _billing_error(),
        _idle(BetaManagedAgentsSessionEndTurn(type="end_turn")),
    ]

    with (
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.ocean",
            mock_ocean,
        ),
        patch("claude_managed_agents.actions.utils.ocean", mock_ocean),
        _patch_session_events(
            anchor,
            [batch],
            agent_message_batches=[[_agent_message("Recovered.")]],
        ),
    ):
        await processor.handle_event(payload, None)

    logs = mock_ocean.port_client.post_run_logs.call_args.args[1]
    assert [log.level for log in logs] == ["ERROR", "INFO"]
    mock_ocean.port_client.report_run_completed.assert_awaited_once_with(
        run, True, status_label=SESSION_COMPLETED_STATUS_LABEL
    )
    assert run.output == {
        "sessionId": "s1",
        "userMessageEventId": _ANCHOR_ID,
        "response": "Recovered.",
        **_STANDARD_COMPLETION,
    }


@pytest.mark.asyncio
async def test_trigger_reports_failure_when_transcript_has_error() -> None:
    anchor = _user_message("Just return ok!")
    payload = _webhook_payload()
    processor = TriggerAgentWebhookProcessor(_event(payload["data"]))

    run = _wf_node_run()
    mock_ocean = MagicMock()
    mock_ocean.port_client.find_run_by_external_id = AsyncMock(return_value=run)
    mock_ocean.port_client.is_run_in_progress = MagicMock(return_value=True)
    mock_ocean.port_client.post_run_logs = AsyncMock()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    batch: list[BetaManagedAgentsSessionEvent] = [
        _billing_error(),
        _idle(BetaManagedAgentsSessionRetriesExhausted(type="retries_exhausted")),
    ]

    with (
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.ocean",
            mock_ocean,
        ),
        patch("claude_managed_agents.actions.utils.ocean", mock_ocean),
        _patch_session_events(anchor, [batch]),
    ):
        await processor.handle_event(payload, None)

    logs = mock_ocean.port_client.post_run_logs.call_args.args[1]
    assert [log.message for log in logs] == [
        "Session error (billing_error): Your credit balance is too low "
        "to access the Anthropic API.",
    ]
    assert [log.level for log in logs] == ["ERROR"]
    mock_ocean.port_client.report_run_completed.assert_awaited_once_with(
        run, False, status_label=SESSION_FAILED_STATUS_LABEL
    )
    assert run.output == {
        "sessionId": "s1",
        "userMessageEventId": _ANCHOR_ID,
        "error": "Session error (billing_error): Your credit balance is too low "
        "to access the Anthropic API.",
        **_STANDARD_COMPLETION,
    }


@pytest.mark.asyncio
async def test_trigger_reports_success_when_transient_error_recovered() -> None:
    anchor = _user_message("hello")
    payload = _webhook_payload()
    processor = TriggerAgentWebhookProcessor(_event(payload["data"]))

    run = _wf_node_run()
    mock_ocean = MagicMock()
    mock_ocean.port_client.find_run_by_external_id = AsyncMock(return_value=run)
    mock_ocean.port_client.is_run_in_progress = MagicMock(return_value=True)
    mock_ocean.port_client.post_run_logs = AsyncMock()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    batch: list[BetaManagedAgentsSessionEvent] = [
        _rate_limited_retrying(),
        _idle(BetaManagedAgentsSessionEndTurn(type="end_turn")),
    ]

    with (
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.ocean",
            mock_ocean,
        ),
        patch("claude_managed_agents.actions.utils.ocean", mock_ocean),
        _patch_session_events(anchor, [batch]),
    ):
        await processor.handle_event(payload, None)

    logs = mock_ocean.port_client.post_run_logs.call_args.args[1]
    assert [log.message for log in logs] == [
        "Session error (model_rate_limited_error): Rate limited",
    ]
    assert [log.level for log in logs] == ["WARN"]
    assert mock_ocean.port_client.report_run_completed.call_args.args[1] is True
    assert (
        mock_ocean.port_client.report_run_completed.call_args.kwargs["status_label"]
        == SESSION_COMPLETED_STATUS_LABEL
    )
    anchor = _user_message("try again")
    payload = _webhook_payload()
    processor = TriggerAgentWebhookProcessor(_event(payload["data"]))

    run = _wf_node_run()
    mock_ocean = MagicMock()
    mock_ocean.port_client.find_run_by_external_id = AsyncMock(return_value=run)
    mock_ocean.port_client.is_run_in_progress = MagicMock(return_value=True)
    mock_ocean.port_client.post_run_logs = AsyncMock()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    failed_batch: list[BetaManagedAgentsSessionEvent] = [
        _idle(BetaManagedAgentsSessionRetriesExhausted(type="retries_exhausted")),
    ]

    with (
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.ocean",
            mock_ocean,
        ),
        patch("claude_managed_agents.actions.utils.ocean", mock_ocean),
        _patch_session_events(anchor, [failed_batch]),
    ):
        await processor.handle_event(payload, None)

    assert mock_ocean.port_client.report_run_completed.call_args.args[1] is False
    assert (
        mock_ocean.port_client.report_run_completed.call_args.kwargs["status_label"]
        == SESSION_FAILED_STATUS_LABEL
    )
    anchor = _user_message("go")
    payload = _webhook_payload(event_type="session.status_terminated")
    processor = TriggerAgentWebhookProcessor(_event(payload["data"]))

    run = _wf_node_run()
    mock_ocean = MagicMock()
    mock_ocean.port_client.find_run_by_external_id = AsyncMock(return_value=run)
    mock_ocean.port_client.is_run_in_progress = MagicMock(return_value=True)
    mock_ocean.port_client.post_run_logs = AsyncMock()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    with (
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.ocean",
            mock_ocean,
        ),
        patch("claude_managed_agents.actions.utils.ocean", mock_ocean),
        _patch_session_events(anchor, []),
    ):
        await processor.handle_event(payload, None)

    assert mock_ocean.port_client.report_run_completed.call_args.args[1] is False
    assert (
        mock_ocean.port_client.report_run_completed.call_args.kwargs["status_label"]
        == SESSION_FAILED_STATUS_LABEL
    )


@pytest.mark.asyncio
async def test_trigger_completes_run_when_error_inspection_fails() -> None:
    anchor = _user_message("go")
    payload = _webhook_payload()
    processor = TriggerAgentWebhookProcessor(_event(payload["data"]))

    run = _wf_node_run()
    mock_ocean = MagicMock()
    mock_ocean.port_client.find_run_by_external_id = AsyncMock(return_value=run)
    mock_ocean.port_client.is_run_in_progress = MagicMock(return_value=True)
    mock_ocean.port_client.post_run_logs = AsyncMock()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    client = MagicMock()

    async def _failing_events(_session_id: str, **kwargs: Any) -> Any:
        if kwargs.get("types") == ["user.message"]:
            yield [anchor]
            return
        if kwargs.get("types") == ["session.status_idle"]:
            return
        raise RuntimeError("api down")

    client.get_session_events = _failing_events
    _stub_session_usage_client(client)

    with (
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.ocean",
            mock_ocean,
        ),
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.create_anthropic_client",
            return_value=client,
        ),
    ):
        await processor.handle_event(payload, None)

    mock_ocean.port_client.post_run_logs.assert_not_awaited()
    mock_ocean.port_client.report_run_completed.assert_awaited_once()
    assert mock_ocean.port_client.report_run_completed.call_args.args[1] is True
    assert run.output == {
        "sessionId": "s1",
        "userMessageEventId": _ANCHOR_ID,
        **_STANDARD_COMPLETION,
    }


@pytest.mark.asyncio
async def test_trigger_skips_when_report_disabled() -> None:
    anchor = _user_message("go")
    payload = _webhook_payload()
    processor = TriggerAgentWebhookProcessor(_event(payload["data"]))

    run = _wf_node_run(report_status=False)
    mock_ocean = MagicMock()
    mock_ocean.port_client.find_run_by_external_id = AsyncMock(return_value=run)
    mock_ocean.port_client.is_run_in_progress = MagicMock(return_value=True)
    mock_ocean.port_client.report_run_completed = AsyncMock()

    with (
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.ocean",
            mock_ocean,
        ),
        _patch_session_events(anchor, []),
    ):
        await processor.handle_event(payload, None)

    mock_ocean.port_client.report_run_completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_trigger_new_session_skips_prior_idle_lookup() -> None:
    """A run with no ``sessionId`` in execution_properties is a fresh session;
    the prior-idle lookup must not be dispatched at all."""
    anchor = _user_message("do the thing")
    payload = _webhook_payload()
    processor = TriggerAgentWebhookProcessor(_event(payload["data"]))

    run = _wf_node_run()
    mock_ocean = MagicMock()
    mock_ocean.port_client.find_run_by_external_id = AsyncMock(return_value=run)
    mock_ocean.port_client.is_run_in_progress = MagicMock(return_value=True)
    mock_ocean.port_client.post_run_logs = AsyncMock()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    batch: list[BetaManagedAgentsSessionEvent] = [
        _idle(BetaManagedAgentsSessionEndTurn(type="end_turn")),
    ]

    async def _gen(_session_id: str, **kwargs: Any) -> Any:
        if kwargs.get("types") == ["user.message"] and kwargs.get("order") == "desc":
            yield [anchor]
            return
        if kwargs.get("types") == ["session.status_idle"]:
            raise AssertionError(
                "prior-idle lookup must be skipped for a fresh session"
            )
        if kwargs.get("types") == _INTERACTION_EVENT_TYPES:
            yield batch
            return

    client = MagicMock()
    client.get_session_events = _gen
    _stub_session_usage_client(client)

    with (
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.ocean",
            mock_ocean,
        ),
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.create_anthropic_client",
            return_value=client,
        ),
    ):
        await processor.handle_event(payload, None)

    mock_ocean.port_client.report_run_completed.assert_awaited_once()
    assert mock_ocean.port_client.report_run_completed.call_args.args[1] is True


@pytest.mark.asyncio
async def test_trigger_delayed_webhook_anchors_prior_run() -> None:
    """A newer user message after webhook time must not steal correlation."""
    anchor_a = _user_message("run A", event_id="msg_a", processed_at=_TS)
    _user_message(
        "run B",
        event_id="msg_b",
        processed_at=datetime(2026, 6, 15, 9, 5, tzinfo=UTC),
    )
    payload = _webhook_payload(created_at=_WH_TS)
    processor = TriggerAgentWebhookProcessor(_event(payload["data"]))

    run = _wf_node_run()
    mock_ocean = MagicMock()
    mock_ocean.port_client.find_run_by_external_id = AsyncMock(return_value=run)
    mock_ocean.port_client.is_run_in_progress = MagicMock(return_value=True)
    mock_ocean.port_client.post_run_logs = AsyncMock()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    batch_a: list[BetaManagedAgentsSessionEvent] = [
        _idle(BetaManagedAgentsSessionEndTurn(type="end_turn")),
    ]

    async def _gen(_session_id: str, **kwargs: Any) -> Any:
        if kwargs.get("types") == ["user.message"] and kwargs.get("order") == "desc":
            yield [anchor_a]
            return
        if (
            kwargs.get("types") == ["session.status_idle"]
            and kwargs.get("order") == "desc"
        ):
            return
        if (
            kwargs.get("types") == _INTERACTION_EVENT_TYPES
            and kwargs.get("created_at_gt") is None
            and kwargs.get("created_at_lte") is not None
        ):
            yield batch_a

    client = MagicMock()
    client.get_session_events = _gen
    _stub_session_usage_client(client)

    with (
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.ocean",
            mock_ocean,
        ),
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.create_anthropic_client",
            return_value=client,
        ),
    ):
        await processor.handle_event(payload, None)

    mock_ocean.port_client.find_run_by_external_id.assert_awaited_once_with(
        build_external_id("s1", "msg_a")
    )
    mock_ocean.port_client.post_run_logs.assert_not_awaited()
    mock_ocean.port_client.report_run_completed.assert_awaited_once()


@pytest.mark.asyncio
async def test_trigger_continuation_scopes_errors_to_current_interaction() -> None:
    """Errors from a prior turn must not appear in a continuation run's logs."""
    turn_one_idle_ts = datetime(2026, 6, 15, 16, 50, 40, tzinfo=UTC)
    turn_two_anchor = _user_message(
        "Try again!",
        event_id="msg_turn_2",
        processed_at=datetime(2026, 6, 15, 16, 50, 41, tzinfo=UTC),
    )
    payload = _webhook_payload(created_at=datetime(2026, 6, 15, 16, 50, 43, tzinfo=UTC))
    processor = TriggerAgentWebhookProcessor(_event(payload["data"]))

    run = _wf_node_run(session_id="s1")
    mock_ocean = MagicMock()
    mock_ocean.port_client.find_run_by_external_id = AsyncMock(return_value=run)
    mock_ocean.port_client.is_run_in_progress = MagicMock(return_value=True)
    mock_ocean.port_client.post_run_logs = AsyncMock()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    turn_one_idle = BetaManagedAgentsSessionStatusIdleEvent(
        id="idle_turn_1",
        type="session.status_idle",
        processed_at=turn_one_idle_ts,
        stop_reason=BetaManagedAgentsSessionEndTurn(type="end_turn"),
    )
    turn_two_error = BetaManagedAgentsSessionErrorEvent(
        id="err_turn_2",
        type="session.error",
        processed_at=datetime(2026, 6, 15, 16, 50, 41, 753573, tzinfo=UTC),
        error=BetaManagedAgentsBillingError(
            type="billing_error",
            message="Your credit balance is too low to access the Anthropic API.",
            retry_status=BetaManagedAgentsRetryStatusExhausted(type="exhausted"),
        ),
    )
    interaction_batch: list[BetaManagedAgentsSessionEvent] = [
        turn_two_error,
        _idle(BetaManagedAgentsSessionRetriesExhausted(type="retries_exhausted")),
    ]

    async def _gen(_session_id: str, **kwargs: Any) -> Any:
        if kwargs.get("types") == ["user.message"] and kwargs.get("order") == "desc":
            yield [turn_two_anchor]
            return
        if (
            kwargs.get("types") == ["session.status_idle"]
            and kwargs.get("order") == "desc"
            and kwargs.get("created_at_lt") is not None
        ):
            yield [turn_one_idle]
            return
        if (
            kwargs.get("types") == _INTERACTION_EVENT_TYPES
            and kwargs.get("created_at_gt") == turn_one_idle_ts
        ):
            yield interaction_batch

    client = MagicMock()
    client.get_session_events = _gen
    _stub_session_usage_client(client)

    with (
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.ocean",
            mock_ocean,
        ),
        patch("claude_managed_agents.actions.utils.ocean", mock_ocean),
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.create_anthropic_client",
            return_value=client,
        ),
    ):
        await processor.handle_event(payload, None)

    mock_ocean.port_client.find_run_by_external_id.assert_awaited_once_with(
        build_external_id("s1", "msg_turn_2")
    )
    logs = mock_ocean.port_client.post_run_logs.call_args.args[1]
    assert len(logs) == 1
    assert "billing_error" in logs[0].message
    mock_ocean.port_client.report_run_completed.assert_awaited_once_with(
        run, False, status_label=SESSION_FAILED_STATUS_LABEL
    )
    assert run.output == {
        "sessionId": "s1",
        "userMessageEventId": _ANCHOR_ID,
        "error": "Session error (billing_error): Your credit balance is too low "
        "to access the Anthropic API.",
        **_STANDARD_COMPLETION,
    }


@pytest.mark.asyncio
async def test_user_message_after_idle_still_scopes_via_prior_idle() -> None:
    """When user.message appears after idle in the stream, prior idle still scopes errors."""
    wh_ts = datetime(2026, 6, 15, 16, 50, 43, tzinfo=UTC)
    prior_idle_ts = datetime(2026, 6, 15, 16, 50, 40, tzinfo=UTC)
    msg_ts = datetime(2026, 6, 15, 16, 50, 41, tzinfo=UTC)
    err_ts = datetime(2026, 6, 15, 16, 50, 41, 753573, tzinfo=UTC)
    idle_ts = datetime(2026, 6, 15, 16, 50, 42, 169848, tzinfo=UTC)

    anchor = BetaManagedAgentsUserMessageEvent(
        id="msg_try_again",
        type="user.message",
        content=[BetaManagedAgentsTextBlock(type="text", text="Try again!")],
        processed_at=msg_ts,
    )
    payload = _webhook_payload(created_at=wh_ts)
    processor = TriggerAgentWebhookProcessor(_event(payload["data"]))

    run = _wf_node_run(session_id="s1")
    mock_ocean = MagicMock()
    mock_ocean.port_client.find_run_by_external_id = AsyncMock(return_value=run)
    mock_ocean.port_client.is_run_in_progress = MagicMock(return_value=True)
    mock_ocean.port_client.post_run_logs = AsyncMock()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    prior_idle = BetaManagedAgentsSessionStatusIdleEvent(
        id="idle_turn_1",
        type="session.status_idle",
        processed_at=prior_idle_ts,
        stop_reason=BetaManagedAgentsSessionEndTurn(type="end_turn"),
    )
    billing = BetaManagedAgentsSessionErrorEvent(
        id="err_2",
        type="session.error",
        processed_at=err_ts,
        error=BetaManagedAgentsBillingError(
            type="billing_error",
            message="Your credit balance is too low to access the Anthropic API.",
            retry_status=BetaManagedAgentsRetryStatusExhausted(type="exhausted"),
        ),
    )
    idle = BetaManagedAgentsSessionStatusIdleEvent(
        id="idle_2",
        type="session.status_idle",
        processed_at=idle_ts,
        stop_reason=BetaManagedAgentsSessionRetriesExhausted(type="retries_exhausted"),
    )

    async def _gen(_session_id: str, **kwargs: Any) -> Any:
        if kwargs.get("types") == ["user.message"] and kwargs.get("order") == "desc":
            yield [anchor]
            return
        if (
            kwargs.get("types") == ["session.status_idle"]
            and kwargs.get("order") == "desc"
            and kwargs.get("created_at_lt") is not None
        ):
            yield [prior_idle]
            return
        if (
            kwargs.get("types") == _INTERACTION_EVENT_TYPES
            and kwargs.get("created_at_gt") == prior_idle_ts
        ):
            yield [billing, idle]

    client = MagicMock()
    client.get_session_events = _gen
    _stub_session_usage_client(client)

    with (
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.ocean",
            mock_ocean,
        ),
        patch("claude_managed_agents.actions.utils.ocean", mock_ocean),
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.create_anthropic_client",
            return_value=client,
        ),
    ):
        await processor.handle_event(payload, None)

    logs = mock_ocean.port_client.post_run_logs.call_args.args[1]
    assert len(logs) == 1
    assert "billing_error" in logs[0].message
    mock_ocean.port_client.report_run_completed.assert_awaited_once_with(
        run, False, status_label=SESSION_FAILED_STATUS_LABEL
    )
    assert run.output == {
        "sessionId": "s1",
        "userMessageEventId": _ANCHOR_ID,
        "error": "Session error (billing_error): Your credit balance is too low "
        "to access the Anthropic API.",
        **_STANDARD_COMPLETION,
    }


@pytest.mark.asyncio
async def test_trigger_completion_includes_url_when_session_fetch_fails() -> None:
    anchor = _user_message("do the thing")
    payload = _webhook_payload()
    processor = TriggerAgentWebhookProcessor(_event(payload["data"]))

    run = _wf_node_run()
    mock_ocean = MagicMock()
    mock_ocean.port_client.find_run_by_external_id = AsyncMock(return_value=run)
    mock_ocean.port_client.is_run_in_progress = MagicMock(return_value=True)
    mock_ocean.port_client.post_run_logs = AsyncMock()
    mock_ocean.port_client.report_run_completed = AsyncMock()

    batch: list[BetaManagedAgentsSessionEvent] = [
        _idle(BetaManagedAgentsSessionEndTurn(type="end_turn")),
    ]

    with (
        patch(
            "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor.ocean",
            mock_ocean,
        ),
        _patch_session_events(anchor, [batch]) as create_client,
    ):
        client = create_client.return_value
        client.get_session = AsyncMock(side_effect=RuntimeError("api down"))
        await processor.handle_event(payload, None)

    assert run.output == {
        "sessionId": "s1",
        "userMessageEventId": _ANCHOR_ID,
        "url": _SESSION_URL,
    }


def test_status_labels_are_two_words_max() -> None:
    for label in (SESSION_COMPLETED_STATUS_LABEL, SESSION_FAILED_STATUS_LABEL):
        assert len(label.split()) <= 2, label


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "markers, posted_here",
    [
        ([None], ["m1", "m2"]),
        (["posted:other-run"], ["m1", "m2"]),
        (["posted:{run}"], []),
        (["streaming:{run}", "posted:{run}"], []),
        (["streaming:{run}"], ["m1", "m2"]),
        (["partial:{run}:m1"], ["m2"]),
        (["streaming:{run}", "partial:{run}:m2"], []),
        (["partial:{run}:prompt"], ["m1", "m2"]),
        (["partial:other-run:m1"], ["m1", "m2"]),
    ],
)
async def test_trigger_posts_only_the_lines_the_live_stream_did_not(
    markers: list[str | None], posted_here: list[str]
) -> None:
    payload = _webhook_payload()
    processor = TriggerAgentWebhookProcessor(_event(payload["data"]))
    run = _wf_node_run()
    sessions = [
        MagicMock(
            metadata=(
                {LIVE_LOGS_METADATA_KEY: marker.format(run=run.id)} if marker else {}
            )
        )
        for marker in markers
    ]

    async def _fetch(_session_id: str) -> MagicMock:
        return sessions.pop(0) if len(sessions) > 1 else sessions[0]

    mock_ocean = MagicMock()
    mock_ocean.port_client.find_run_by_external_id = AsyncMock(return_value=run)
    mock_ocean.port_client.is_run_in_progress = MagicMock(return_value=True)
    mock_ocean.port_client.report_run_completed = AsyncMock()
    post_logs = AsyncMock()
    module = "claude_managed_agents.webhook_processors.trigger_agent_webhook_processor"

    with (
        patch(f"{module}.ocean", mock_ocean),
        patch(f"{module}.post_interaction_logs", post_logs),
        patch(f"{module}.asyncio.sleep", AsyncMock()),
        patch.object(processor, "_fetch_session", _fetch),
        patch.object(
            processor,
            "_build_standard_completion_output",
            AsyncMock(return_value=TriggerAgentSessionOutput(url="u")),
        ),
        _patch_session_events(
            _user_message("go"),
            [
                [
                    _agent_message("first").model_copy(update={"id": "m1"}),
                    _agent_message("done").model_copy(update={"id": "m2"}),
                ]
            ],
        ),
    ):
        await processor.handle_event(payload, None)

    assert post_logs.await_args is not None
    assert [event.id for event in post_logs.await_args.args[1]] == posted_here
