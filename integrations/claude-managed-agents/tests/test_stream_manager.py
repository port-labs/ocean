import asyncio
import sys
from collections.abc import AsyncIterator, Generator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from anthropic.types.beta.sessions import (
    BetaManagedAgentsAgentMCPToolUseEvent,
    BetaManagedAgentsAgentMessageEvent,
    BetaManagedAgentsAgentToolUseEvent,
    BetaManagedAgentsSessionEndTurn,
    BetaManagedAgentsSessionStatusIdleEvent,
    BetaManagedAgentsTextBlock,
    BetaManagedAgentsUserMessageEvent,
)

from claude_managed_agents.actions.utils import (
    LIVE_LOGS_METADATA_KEY,
    format_session_event,
)
from claude_managed_agents.stream_manager import StreamManager

_TS = datetime(2026, 1, 1, tzinfo=UTC)
_MODULE = "claude_managed_agents.stream_manager"


def _prompt(event_id: str) -> BetaManagedAgentsUserMessageEvent:
    return BetaManagedAgentsUserMessageEvent(
        id=event_id,
        type="user.message",
        content=[BetaManagedAgentsTextBlock(type="text", text="go")],
    )


def _message(event_id: str, text: str) -> BetaManagedAgentsAgentMessageEvent:
    return BetaManagedAgentsAgentMessageEvent(
        id=event_id,
        type="agent.message",
        content=[BetaManagedAgentsTextBlock(type="text", text=text)],
        processed_at=_TS,
    )


def _tool(
    event_id: str, name: str, tool_input: dict[str, object]
) -> BetaManagedAgentsAgentToolUseEvent:
    return BetaManagedAgentsAgentToolUseEvent(
        id=event_id,
        type="agent.tool_use",
        name=name,
        input=tool_input,
        processed_at=_TS,
    )


def _idle(event_id: str) -> BetaManagedAgentsSessionStatusIdleEvent:
    return BetaManagedAgentsSessionStatusIdleEvent(
        id=event_id,
        type="session.status_idle",
        stop_reason=BetaManagedAgentsSessionEndTurn(type="end_turn"),
        processed_at=_TS,
    )


class _FakeStream:
    def __init__(self, events: list[Any]) -> None:
        self._events = events

    async def __aenter__(self) -> "_FakeStream":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def __aiter__(self) -> AsyncIterator[Any]:
        for event in self._events:
            yield event


def _client(history: list[Any], live: list[Any]) -> MagicMock:
    """``history`` is oldest first; the events API is read newest first."""

    async def _list(_session_id: str, **_: Any) -> AsyncIterator[list[Any]]:
        yield history[::-1]

    client = MagicMock()
    client.get_session_events = _list
    client.update_session = AsyncMock()
    client.async_client.beta.sessions.events.stream = AsyncMock(
        return_value=_FakeStream(live)
    )
    return client


@pytest.fixture
def post_run_logs() -> Generator[AsyncMock, None, None]:
    mock_ocean = MagicMock()
    mock_ocean.port_client.post_run_logs = AsyncMock()
    with patch(f"{_MODULE}.ocean", mock_ocean):
        yield mock_ocean.port_client.post_run_logs


def _posted(post_run_logs: AsyncMock) -> list[str]:
    return [
        log.message for call in post_run_logs.await_args_list for log in call.args[1]
    ]


async def _stream_to_end(
    client: MagicMock, after_event_id: str | None
) -> StreamManager:
    manager = StreamManager(max_concurrent=1, flush_interval=60, flush_batch_size=25)
    run = MagicMock(id="run-1")
    with patch(f"{_MODULE}.create_anthropic_client", return_value=client):
        assert await manager.track("s1", run, after_event_id=after_event_id)
        await asyncio.wait_for(manager._tasks["s1"], timeout=1)
    return manager


@pytest.mark.asyncio
async def test_streams_from_the_prompt_until_the_turn_ends(
    post_run_logs: AsyncMock,
) -> None:
    early = _message("m1", "starting")
    client = _client(
        history=[_message("m0", "previous turn"), _prompt("p1"), early],
        live=[early, _tool("t1", "bash", {}), _idle("i1")],
    )

    manager = await _stream_to_end(client, after_event_id="p1")

    assert _posted(post_run_logs) == ["starting", "Tool: bash"]
    client.update_session.assert_awaited_once_with(
        "s1", metadata={LIVE_LOGS_METADATA_KEY: "run-1"}
    )
    assert manager._sessions == {}
    assert await manager.track("s2", MagicMock(id="run-2"))
    await manager.untrack("s2")


@pytest.mark.asyncio
async def test_releases_logs_when_a_post_fails(post_run_logs: AsyncMock) -> None:
    post_run_logs.side_effect = RuntimeError("rejected")
    client = _client(history=[_prompt("p1")], live=[_message("m1", "a"), _idle("i1")])

    await _stream_to_end(client, after_event_id="p1")

    assert client.update_session.await_args_list[-1].kwargs == {
        "metadata": {LIVE_LOGS_METADATA_KEY: None}
    }


@pytest.mark.asyncio
async def test_does_not_own_logs_without_the_prompt_event(
    post_run_logs: AsyncMock,
) -> None:
    client = _client(history=[], live=[_message("m1", "a"), _idle("i1")])

    await _stream_to_end(client, after_event_id=None)

    assert _posted(post_run_logs) == ["a"]
    client.update_session.assert_not_awaited()


@pytest.mark.parametrize(
    "name, tool_input, expected",
    [
        ("read", {"file_path": "src/a.ts"}, "Tool: read src/a.ts"),
        ("bash", {"command": "TOKEN=secret make"}, "Tool: bash"),
        ("grep", {"file_path": "src/a.ts"}, "Tool: grep"),
    ],
)
def test_tool_lines_show_only_file_paths(
    name: str, tool_input: dict[str, object], expected: str
) -> None:
    log = format_session_event(_tool("t1", name, tool_input))

    assert log is not None
    assert log.message == expected


def test_mcp_tool_lines_name_the_server() -> None:
    log = format_session_event(
        BetaManagedAgentsAgentMCPToolUseEvent(
            id="t1",
            type="agent.mcp_tool_use",
            mcp_server_name="port",
            name="report_work_item",
            input={"summary": "private"},
            processed_at=_TS,
        )
    )

    assert log is not None
    assert log.message == "Tool: port / report_work_item"


@pytest.mark.asyncio
@pytest.mark.parametrize("handles_webhooks", [True, False])
async def test_actions_process_starts_the_stream_manager(
    handles_webhooks: bool,
) -> None:
    mock_ocean = MagicMock()
    mock_ocean.on_resync.return_value = lambda handler: handler
    mock_ocean.on_start.return_value = lambda handler: handler
    mock_ocean.app.base_url = None
    mock_ocean.app.config.event_listener.should_run_actions = True
    mock_ocean.app.config.event_listener.should_process_webhooks = handles_webhooks
    manager = MagicMock()
    manager.start = AsyncMock()

    with (
        patch("port_ocean.context.ocean.ocean", mock_ocean),
        patch(
            "claude_managed_agents.webhook_processors.registry.register_live_events_webhooks"
        ),
        patch("claude_managed_agents.actions.registry.register_action_executors"),
        patch.dict(sys.modules),
    ):
        sys.modules.pop("main", None)
        import main

        with (
            patch.object(main, "get_stream_manager", return_value=manager),
            patch.object(main, "reattach_active_sessions", AsyncMock()),
            patch.object(main, "signal_handler", new=MagicMock()),
        ):
            await main.on_start()

    manager.start.assert_awaited_once()
