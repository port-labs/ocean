import asyncio
import sys
from collections.abc import AsyncIterator, Generator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from anthropic import BadRequestError, NotFoundError
from anthropic.types.beta.sessions import (
    BetaManagedAgentsAgentMCPToolUseEvent,
    BetaManagedAgentsAgentMessageEvent,
    BetaManagedAgentsAgentToolUseEvent,
    BetaManagedAgentsSessionEndTurn,
    BetaManagedAgentsSessionStatusIdleEvent,
    BetaManagedAgentsSessionStatusTerminatedEvent,
    BetaManagedAgentsTextBlock,
    BetaManagedAgentsUserMessageEvent,
)

from port_ocean.core.models import ActionRun, WorkflowNodeRun

from claude_managed_agents.actions.utils import (
    LIVE_LOGS_METADATA_KEY,
    MAX_LOG_MESSAGE_CHARS,
    format_session_event,
    post_log_batches,
)
from claude_managed_agents.stream_manager import (
    StreamManager,
    reattach_active_sessions,
)

_TS = datetime(2026, 1, 1, tzinfo=UTC)
_MODULE = "claude_managed_agents.stream_manager"
_UTILS = "claude_managed_agents.actions.utils"


def _run(run_id: str = "run-1") -> MagicMock:
    return MagicMock(spec=WorkflowNodeRun, id=run_id)


def _marks(client: MagicMock) -> list[str | None]:
    return [
        call.kwargs["metadata"][LIVE_LOGS_METADATA_KEY]
        for call in client.update_session.await_args_list
        if LIVE_LOGS_METADATA_KEY in call.kwargs["metadata"]
    ]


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


def _bad_request(message: str) -> BadRequestError:
    response = httpx.Response(400, request=httpx.Request("GET", "https://x"))
    return BadRequestError(message, response=response, body=None)


def _client(history: list[Any], live: list[Any]) -> MagicMock:
    """``history`` is oldest first; the events API is read newest first."""

    async def _list(
        _session_id: str, *, types: list[str], **_: Any
    ) -> AsyncIterator[list[Any]]:
        # The stream sends this event, but the events API rejects it as a filter.
        if "session.deleted" in types:
            raise _bad_request('unknown event type "session.deleted"')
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
    with patch(f"{_UTILS}.ocean", mock_ocean):
        yield mock_ocean.port_client.post_run_logs


def _posted(post_run_logs: AsyncMock) -> list[str]:
    return [
        log.message for call in post_run_logs.await_args_list for log in call.args[1]
    ]


async def _stream_to_end(
    client: MagicMock, after_event_id: str | None
) -> StreamManager:
    manager = StreamManager(max_concurrent=1, flush_interval=60, flush_batch_size=25)
    with patch(f"{_MODULE}.create_anthropic_client", return_value=client):
        assert await manager.track("s1", _run(), after_event_id=after_event_id)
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
    assert _marks(client) == ["streaming:run-1", "posted:run-1"]
    assert manager._sessions == {}


@pytest.mark.asyncio
async def test_releases_logs_when_a_post_fails(post_run_logs: AsyncMock) -> None:
    post_run_logs.side_effect = RuntimeError("rejected")
    client = _client(history=[_prompt("p1")], live=[_message("m1", "a"), _idle("i1")])

    await _stream_to_end(client, after_event_id="p1")

    assert _marks(client) == ["streaming:run-1", "partial:run-1:p1"]


@pytest.mark.asyncio
async def test_retries_the_lines_of_a_failed_post(post_run_logs: AsyncMock) -> None:
    post_run_logs.side_effect = [RuntimeError("busy"), None]
    client = _client(
        history=[_prompt("p1")],
        live=[_message("m1", "a"), _message("m2", "b"), _idle("i1")],
    )

    await _stream_to_end(client, after_event_id="p1")

    assert _posted(post_run_logs) == ["a", "a", "b"]  # the failed call, then the retry
    assert _marks(client) == [
        "streaming:run-1",
        "partial:run-1:p1",
        "streaming:run-1",
        "posted:run-1",
    ]


@pytest.mark.asyncio
async def test_does_not_own_logs_without_the_prompt_event(
    post_run_logs: AsyncMock,
) -> None:
    client = _client(history=[], live=[_message("m1", "a"), _idle("i1")])

    await _stream_to_end(client, after_event_id=None)

    assert _posted(post_run_logs) == ["a"]
    client.update_session.assert_not_awaited()


@pytest.mark.asyncio
async def test_marks_posted_when_the_turn_ended_before_the_stream_opened(
    post_run_logs: AsyncMock,
) -> None:
    client = _client(history=[_prompt("p1"), _message("m1", "a"), _idle("i1")], live=[])

    await _stream_to_end(client, after_event_id="p1")

    assert _posted(post_run_logs) == ["a"]
    assert _marks(client) == ["streaming:run-1", "posted:run-1"]


@pytest.mark.asyncio
async def test_terminated_session_found_on_catch_up_ends_the_stream(
    post_run_logs: AsyncMock,
) -> None:
    terminated = BetaManagedAgentsSessionStatusTerminatedEvent(
        id="x1", type="session.status_terminated", processed_at=_TS
    )
    client = _client(history=[_prompt("p1"), terminated], live=[])

    manager = await _stream_to_end(client, after_event_id="p1")

    assert manager._sessions == {}


@pytest.mark.asyncio
async def test_deleted_session_ends_the_stream(post_run_logs: AsyncMock) -> None:
    client = _client(history=[], live=[])
    response = httpx.Response(404, request=httpx.Request("GET", "https://x"))
    client.async_client.beta.sessions.events.stream.side_effect = NotFoundError(
        "gone", response=response, body=None
    )

    manager = await _stream_to_end(client, after_event_id="p1")

    assert manager._sessions == {}


@pytest.mark.asyncio
async def test_reconnect_reads_the_events_it_missed(post_run_logs: AsyncMock) -> None:
    first, missed = _message("m1", "first"), _message("m2", "missed")
    history: list[Any] = [_prompt("p1")]
    client = _client(history=[], live=[])

    async def _list(_session_id: str, **_: Any) -> AsyncIterator[list[Any]]:
        yield history[::-1]

    async def _open(*_: Any, **__: Any) -> _FakeStream:
        if client.async_client.beta.sessions.events.stream.await_count == 1:
            return _FakeStream([first])
        history.extend([first, missed])
        return _FakeStream([_idle("i1")])

    client.get_session_events = _list
    client.async_client.beta.sessions.events.stream = AsyncMock(side_effect=_open)

    with patch(f"{_MODULE}._INITIAL_RECONNECT_BACKOFF", 0):
        await _stream_to_end(client, after_event_id="p1")

    assert _posted(post_run_logs) == ["first", "missed"]
    assert _marks(client) == [
        "streaming:run-1",
        "partial:run-1:m1",
        "streaming:run-1",
        "posted:run-1",
    ]


@pytest.mark.asyncio
async def test_releases_logs_when_the_stream_fails(post_run_logs: AsyncMock) -> None:
    client = _client(history=[_prompt("p1")], live=[_idle("i1")])

    async def _list(_session_id: str, **_: Any) -> AsyncIterator[list[Any]]:
        if client.async_client.beta.sessions.events.stream.await_count == 1:
            raise RuntimeError("boom")
        yield [_prompt("p1")]

    client.get_session_events = _list

    with patch(f"{_MODULE}._INITIAL_RECONNECT_BACKOFF", 0):
        await _stream_to_end(client, after_event_id="p1")

    assert _marks(client)[:2] == ["streaming:run-1", "partial:run-1:p1"]


@pytest.mark.asyncio
async def test_frees_the_slot_when_claude_rejects_the_request(
    post_run_logs: AsyncMock,
) -> None:
    client = _client(history=[], live=[])

    async def _list(_session_id: str, **_: Any) -> AsyncIterator[list[Any]]:
        raise _bad_request("rejected")
        yield []

    client.get_session_events = _list

    manager = await _stream_to_end(client, after_event_id="p1")

    assert manager._sessions == {}
    assert manager.can_track(_run())
    assert _marks(client) == ["streaming:run-1", "partial:run-1:p1"]
    assert client.async_client.beta.sessions.events.stream.await_count == 1


class _OpenStream(_FakeStream):
    """Sends its events and then stays open."""

    async def __aiter__(self) -> AsyncIterator[Any]:
        for event in self._events:
            yield event
        await asyncio.Event().wait()


@pytest.mark.asyncio
async def test_shutdown_keeps_an_unfinished_post_and_records_the_position(
    post_run_logs: AsyncMock,
) -> None:
    posting = asyncio.Event()

    async def _slow_once(*_: Any, **__: Any) -> None:
        if not posting.is_set():
            posting.set()
            await asyncio.Event().wait()

    post_run_logs.side_effect = _slow_once
    client = _client(history=[_prompt("p1")], live=[])
    client.async_client.beta.sessions.events.stream.return_value = _OpenStream(
        [_message("m1", "a")]
    )
    manager = StreamManager(max_concurrent=1, flush_interval=60, flush_batch_size=25)

    with patch(f"{_MODULE}.create_anthropic_client", return_value=client):
        await manager.track("s1", _run(), after_event_id="p1")
        await asyncio.wait_for(posting.wait(), timeout=1)
        await manager.stop()

    assert _posted(post_run_logs) == ["a", "a"]  # the cancelled call, then the retry
    assert _marks(client) == ["streaming:run-1", "partial:run-1:m1"]


@pytest.mark.asyncio
async def test_untrack_leaves_the_stream_of_another_run(
    post_run_logs: AsyncMock,
) -> None:
    client = _client(history=[_prompt("p1")], live=[])
    client.async_client.beta.sessions.events.stream.return_value = _OpenStream([])
    manager = StreamManager(max_concurrent=1, flush_interval=60, flush_batch_size=25)

    with patch(f"{_MODULE}.create_anthropic_client", return_value=client):
        await manager.track("s1", _run("run-2"), after_event_id="p1")
        await manager.untrack("s1", "run-1")
        assert "s1" in manager._tasks
        await manager.untrack("s1", "run-2")

    assert manager._sessions == {}


@pytest.mark.asyncio
async def test_releases_the_callers_mark_when_it_cannot_connect(
    post_run_logs: AsyncMock,
) -> None:
    client = _client(history=[], live=[])
    response = httpx.Response(404, request=httpx.Request("GET", "https://x"))
    client.async_client.beta.sessions.events.stream.side_effect = NotFoundError(
        "gone", response=response, body=None
    )
    manager = StreamManager(max_concurrent=1, flush_interval=60, flush_batch_size=25)

    with patch(f"{_MODULE}.create_anthropic_client", return_value=client):
        await manager.track("s1", _run(), after_event_id="p1", marked=True)
        await asyncio.wait_for(manager._tasks["s1"], timeout=1)

    assert _marks(client) == ["partial:run-1:p1"]


@pytest.mark.asyncio
async def test_a_new_run_keeps_its_mark_when_it_replaces_a_stream(
    post_run_logs: AsyncMock,
) -> None:
    posted = asyncio.Event()
    post_run_logs.side_effect = lambda *_, **__: posted.set()
    client = _client(history=[_prompt("p1")], live=[])
    client.async_client.beta.sessions.events.stream.return_value = _OpenStream(
        [_message("m1", "a")]
    )
    manager = StreamManager(max_concurrent=2, flush_interval=60, flush_batch_size=25)

    with patch(f"{_MODULE}.create_anthropic_client", return_value=client):
        await manager.track("s1", _run("run-1"), after_event_id="p1")
        await asyncio.wait_for(posted.wait(), timeout=1)
        await manager.track("s1", _run("run-2"), after_event_id="p2", marked=True)

        assert _marks(client) == ["streaming:run-1"]
        await manager.stop()


@pytest.mark.asyncio
async def test_action_runs_are_not_streamed() -> None:
    manager = StreamManager(max_concurrent=1, flush_interval=60, flush_batch_size=25)

    assert not await manager.track("s1", MagicMock(spec=ActionRun, id="r"))


@pytest.mark.asyncio
async def test_cannot_track_without_a_free_slot(post_run_logs: AsyncMock) -> None:
    client = _client(history=[_prompt("p1")], live=[])
    client.async_client.beta.sessions.events.stream.return_value = _OpenStream([])
    manager = StreamManager(max_concurrent=1, flush_interval=60, flush_batch_size=25)

    with patch(f"{_MODULE}.create_anthropic_client", return_value=client):
        assert manager.can_track(_run())
        await manager.track("s1", _run(), after_event_id="p1")

        assert not manager.can_track(_run("run-2"))
        assert not await manager.track("s2", _run("run-2"), after_event_id="p2")
        await manager.stop()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "marker, after_event_id",
    [
        ("partial:run-1:m1", "m1"),
        ("partial:old-run:m1", None),
        ("streaming:run-1", None),
        (None, None),
    ],
)
async def test_reattach_continues_from_the_recorded_event(
    marker: str | None, after_event_id: str | None
) -> None:
    metadata = {"portExternalRunId": "external"}
    if marker:
        metadata[LIVE_LOGS_METADATA_KEY] = marker
    run = _run()
    client = MagicMock()
    client.update_session = AsyncMock()

    async def _sessions(**_: Any) -> AsyncIterator[list[Any]]:
        yield [MagicMock(id="s1", metadata=metadata)]

    client.list_active_sessions = _sessions
    manager = MagicMock(max_concurrent=10)
    manager.track = AsyncMock(return_value=True)
    mock_ocean = MagicMock()
    mock_ocean.port_client.find_run_by_external_id = AsyncMock(return_value=run)

    with (
        patch(f"{_MODULE}.create_anthropic_client", return_value=client),
        patch(f"{_MODULE}.ocean", mock_ocean),
    ):
        await reattach_active_sessions(manager)

    manager.track.assert_awaited_once_with("s1", run, after_event_id=after_event_id)


@pytest.mark.asyncio
async def test_long_logs_are_split_and_truncated(post_run_logs: AsyncMock) -> None:
    log = format_session_event(_message("m1", "\U0001f600" * MAX_LOG_MESSAGE_CHARS))
    assert log is not None
    assert len(log.message.encode("utf-16-le")) <= 2 * MAX_LOG_MESSAGE_CHARS

    await post_log_batches(_run(), [log] * 201)

    assert [len(call.args[1]) for call in post_run_logs.await_args_list] == [
        100,
        100,
        1,
    ]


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
async def test_actions_process_starts_the_stream_manager_and_reattaches(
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
            patch.object(main, "reattach_active_sessions", AsyncMock()) as reattach,
            patch.object(main, "signal_handler", new=MagicMock()),
        ):
            await main.on_start()

    manager.start.assert_awaited_once()
    reattach.assert_awaited_once_with(manager)
