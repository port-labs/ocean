from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass, field
from typing import cast

import httpx
from anthropic import BadRequestError, NotFoundError
from anthropic.types.beta.sessions.beta_managed_agents_agent_message_event import (
    BetaManagedAgentsAgentMessageEvent,
)
from anthropic.types.beta.sessions.beta_managed_agents_session_error_event import (
    BetaManagedAgentsSessionErrorEvent,
)
from anthropic.types.beta.sessions.beta_managed_agents_session_event import (
    BetaManagedAgentsSessionEvent,
)
from anthropic.types.beta.sessions.beta_managed_agents_session_deleted_event import (
    BetaManagedAgentsSessionDeletedEvent,
)
from anthropic.types.beta.sessions.beta_managed_agents_session_status_idle_event import (
    BetaManagedAgentsSessionStatusIdleEvent,
)
from anthropic.types.beta.sessions.beta_managed_agents_session_status_terminated_event import (
    BetaManagedAgentsSessionStatusTerminatedEvent,
)
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import (
    IntegrationRun,
    WorkflowNodeRun,
    WorkflowNodeRunLog,
)

from claude_managed_agents.actions.utils import (
    LIVE_LOGS_METADATA_KEY,
    LOG_EVENT_TYPES,
    MAX_LOG_ENTRIES_PER_REQUEST,
    LiveLogsStatus,
    format_session_event,
    live_logs_marker,
    partial_position,
    post_log_batches,
)
from claude_managed_agents.clients.anthropic_client import AnthropicClient
from claude_managed_agents.clients.client_factory import create_anthropic_client

# The turn is over: the webhook completes the run, and Port accepts no more logs on it.
_END_OF_TURN_TYPES = (
    BetaManagedAgentsSessionStatusIdleEvent,
    BetaManagedAgentsSessionStatusTerminatedEvent,
    BetaManagedAgentsSessionDeletedEvent,
)
# Posted at once, so they reach Port before the webhook completes the run.
_FLUSH_NOW_TYPES = (
    BetaManagedAgentsAgentMessageEvent,
    BetaManagedAgentsSessionErrorEvent,
)
# Events read back after a (re)connect, including the prompt the reading starts from.
# The events API rejects "session.deleted" as a filter, so it is not here.
_CATCH_UP_EVENT_TYPES = [
    "user.message",
    *LOG_EVENT_TYPES,
    "session.status_idle",
    "session.status_terminated",
]

_INITIAL_RECONNECT_BACKOFF = 1.0
_MAX_RECONNECT_BACKOFF = 60.0

_STREAM_TIMEOUT = httpx.Timeout(connect=30.0, read=None, write=5.0, pool=5.0)


@dataclass
class _SessionStream:
    session_id: str
    run: IntegrationRun
    # Where to read from after a (re)connect. None: the stream can't tell what it missed, so it never marks the logs.
    last_event_id: str | None
    # The value last written to the session's LIVE_LOGS_METADATA_KEY.
    marker: str | None = None
    # The last event whose line reached Port; ``last_event_id`` until the first post.
    posted_event_id: str | None = None
    # Lines not posted yet, with the event each one came from.
    buffer: list[tuple[str, WorkflowNodeRunLog]] = field(default_factory=list)
    seen_event_ids: set[str] = field(default_factory=set)
    flush_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    connected: bool = False
    # Another run tracks the session now, and the marker is its.
    superseded: bool = False


class StreamManager:
    """Manages live SSE streams for active Claude sessions.

    Tracks one :class:`asyncio.Task` per session, accumulates formatted log
    entries in a per-session buffer, and flushes them to Port on a periodic
    timer, when the batch-size threshold is hit, and on each agent message.

    Call :meth:`track` from :class:`TriggerAgentExecutor` immediately after the
    prompt is sent. A stream ends by itself when the session goes idle.

    The webhook that completes the run can be handled by another process, so
    the stream marks the session metadata (``LIVE_LOGS_METADATA_KEY``). While
    the mark is ``streaming``, the webhook processor waits. It posts nothing on
    ``posted``, and only the later lines on ``partial``, which the stream writes
    when it stops early or a post fails. Only workflow node runs are streamed: a
    failed post on an action run is not reported.
    """

    def __init__(
        self,
        max_concurrent: int,
        flush_interval: float,
        flush_batch_size: int,
    ) -> None:
        self._max_concurrent = max_concurrent
        self._flush_interval = flush_interval
        self._flush_batch_size = flush_batch_size

        self._sessions: dict[str, _SessionStream] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}

        self._shutdown = asyncio.Event()
        self._flush_task: asyncio.Task[None] | None = None

    def can_track(self, run: IntegrationRun) -> bool:
        """Whether :meth:`track` would accept ``run`` now."""
        return (
            isinstance(run, WorkflowNodeRun) and len(self._tasks) < self._max_concurrent
        )

    async def track(
        self,
        session_id: str,
        run: IntegrationRun,
        after_event_id: str | None = None,
        marked: bool = False,
    ) -> bool:
        """Register ``session_id`` for live streaming.

        ``after_event_id`` is the event to read from, usually the prompt. Without
        it, the stream posts only what it receives and leaves the run's logs to
        the webhook. ``marked`` says the caller already wrote the ``streaming``
        mark.

        Returns ``False`` for action runs, and when the concurrency cap is
        already reached.
        """
        if not isinstance(run, WorkflowNodeRun):
            return False

        if not self.can_track(run):
            logger.warning(
                f"StreamManager at capacity ({self._max_concurrent} concurrent "
                f"streams); session {session_id} will not be streamed live"
            )
            return False

        previous = self._sessions.get(session_id)
        if previous is not None:
            logger.warning(
                f"StreamManager: session {session_id} already tracked; "
                f"re-registering for run {run.id}"
            )
            previous.superseded = True
            await self.untrack(session_id)

        state = _SessionStream(session_id, run, after_event_id)
        state.posted_event_id = after_event_id
        if marked:
            state.marker = live_logs_marker(LiveLogsStatus.STREAMING, run.id)
        self._sessions[session_id] = state

        task = asyncio.create_task(
            self._stream_session(state), name=f"stream-{session_id}"
        )
        task.add_done_callback(lambda _: self._tasks.pop(session_id, None))
        self._tasks[session_id] = task

        logger.info(f"StreamManager: tracking session {session_id} for run {run.id}")
        return True

    async def untrack(self, session_id: str, run_id: str | None = None) -> None:
        """Stop streaming ``session_id`` and flush what is left in its buffer.

        With ``run_id``, a stream that already serves another run is left alone.
        """
        current = self._sessions.get(session_id)
        if current is not None and run_id is not None and current.run.id != run_id:
            return

        task = self._tasks.pop(session_id, None)
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

        state = self._sessions.pop(session_id, None)
        if state is not None:
            await self._flush(state)
            await self._release_logs(state)

    @property
    def max_concurrent(self) -> int:
        return self._max_concurrent

    async def start(self) -> None:
        """Start the background flush loop.  Call once from ``on_start()``."""
        self._flush_task = asyncio.create_task(
            self._flush_loop(), name="stream-manager-flush"
        )
        logger.info(
            f"StreamManager started "
            f"(max_concurrent={self._max_concurrent}, "
            f"flush_interval={self._flush_interval}s, "
            f"flush_batch_size={self._flush_batch_size})"
        )

    async def stop(self) -> None:
        """Graceful shutdown: cancel all stream tasks and flush remaining buffers."""
        self._shutdown.set()

        if self._flush_task is not None and not self._flush_task.done():
            self._flush_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._flush_task

        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

        for state in list(self._sessions.values()):
            await self._flush(state)
            await self._release_logs(state)

    async def _stream_session(self, state: _SessionStream) -> None:
        """Open a live SSE stream for the session and accumulate log entries.

        Reconnects with exponential backoff on any transport error.  Stops
        when the turn ends, when cancelled, or on shutdown.
        """
        session_id = state.session_id
        backoff = _INITIAL_RECONNECT_BACKOFF
        while not self._shutdown.is_set():
            try:
                client = create_anthropic_client()
                stream = await client.async_client.beta.sessions.events.stream(
                    session_id,
                    timeout=_STREAM_TIMEOUT,
                )
                async with stream:
                    state.connected = True
                    await self._mark_logs(state, LiveLogsStatus.STREAMING)
                    # The stream sends only new events, so read the earlier ones after it is open.
                    for missed in await self._read_missed_events(client, state):
                        if await self._handle_event(state, missed):
                            return
                    backoff = _INITIAL_RECONNECT_BACKOFF

                    async for event in stream:
                        if await self._handle_event(
                            state, cast(BetaManagedAgentsSessionEvent, event)
                        ):
                            return

                # Nothing is streamed until the reconnect, so the webhook must not wait for this stream.
                state.connected = False
                await self._flush(state)
                await self._release_logs(state)
                await asyncio.sleep(backoff)
            except asyncio.CancelledError:
                await self._flush(state)
                raise
            except Exception as exc:
                if self._sessions.get(session_id) is not state:
                    return
                state.connected = False
                await self._flush(state)
                await self._release_logs(state)
                if isinstance(exc, NotFoundError):
                    logger.info(f"StreamManager: session {session_id} no longer exists")
                    self._forget(state)
                    return
                if isinstance(exc, BadRequestError):
                    # The same request fails each time, and a retrying stream keeps its slot.
                    logger.error(
                        f"StreamManager: Claude rejected the stream of session "
                        f"{session_id}, so it is not streamed live: {exc!r}"
                    )
                    self._forget(state)
                    return
                logger.warning(
                    f"StreamManager: stream for session {session_id} failed "
                    f"({exc!r}), reconnecting in {backoff:.1f}s"
                )
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, _MAX_RECONNECT_BACKOFF)

    async def _read_missed_events(
        self, client: AnthropicClient, state: _SessionStream
    ) -> list[BetaManagedAgentsSessionEvent]:
        """Events after ``state.last_event_id``, oldest first."""
        if state.last_event_id is None:
            return []

        newest_first: list[BetaManagedAgentsSessionEvent] = []
        async for batch in client.get_session_events(
            state.session_id, types=_CATCH_UP_EVENT_TYPES, order="desc"
        ):
            for event in batch:
                if event.id == state.last_event_id:
                    return newest_first[::-1]
                newest_first.append(event)

        logger.warning(
            f"StreamManager: event {state.last_event_id} not found in session "
            f"{state.session_id}; leaving the run's logs to the webhook"
        )
        await self._release_logs(state)
        state.last_event_id = None
        return []

    async def _handle_event(
        self, state: _SessionStream, event: BetaManagedAgentsSessionEvent
    ) -> bool:
        """Buffer the event's log line. Returns ``True`` when the turn is over."""
        if event.id in state.seen_event_ids:
            return False
        state.seen_event_ids.add(event.id)
        if state.last_event_id is not None and event.type in _CATCH_UP_EVENT_TYPES:
            state.last_event_id = event.id

        try:
            log = format_session_event(event)
        except Exception as exc:
            logger.debug(
                f"StreamManager: skipping unparseable event "
                f"(type={event.type!r}) for session {state.session_id}: {exc!r}"
            )
            log = None

        if log is not None:
            state.buffer.append((event.id, log))
            if len(state.buffer) >= self._flush_batch_size or isinstance(
                event, _FLUSH_NOW_TYPES
            ):
                await self._flush(state)

        if not isinstance(event, _END_OF_TURN_TYPES):
            return False

        logger.info(
            f"StreamManager: turn ended for session {state.session_id} "
            f"({event.type!r}), closing stream"
        )
        await self._flush(state)
        # A failed post leaves lines in the buffer, and the webhook posts them.
        if not state.buffer:
            await self._mark_logs(state, LiveLogsStatus.POSTED)
        self._forget(state)
        return True

    def _forget(self, state: _SessionStream) -> None:
        if self._sessions.get(state.session_id) is state:
            del self._sessions[state.session_id]

    async def _update_metadata(
        self, state: _SessionStream, metadata: dict[str, str | None]
    ) -> bool:
        try:
            await create_anthropic_client().update_session(
                state.session_id, metadata=metadata
            )
            return True
        except Exception as exc:
            logger.warning(
                f"StreamManager: failed to update live logs metadata of session "
                f"{state.session_id} (run {state.run.id}): {exc!r}"
            )
            return False

    async def _mark_logs(self, state: _SessionStream, status: LiveLogsStatus) -> None:
        if state.superseded or state.last_event_id is None:
            return
        position = state.posted_event_id if status == LiveLogsStatus.PARTIAL else None
        marker = live_logs_marker(status, state.run.id, position)
        if marker == state.marker:
            return
        if await self._update_metadata(state, {LIVE_LOGS_METADATA_KEY: marker}):
            state.marker = marker

    async def _release_logs(self, state: _SessionStream) -> None:
        """Stop the webhook waiting, and tell it where to continue from."""
        if state.marker is not None:
            await self._mark_logs(state, LiveLogsStatus.PARTIAL)

    async def _flush(self, state: _SessionStream) -> None:
        """Post buffered lines to Port. Lines that fail stay for the next flush."""
        async with state.flush_lock:
            while state.buffer:
                batch = state.buffer[:MAX_LOG_ENTRIES_PER_REQUEST]
                try:
                    await post_log_batches(
                        state.run, [log for _, log in batch], should_raise=True
                    )
                except Exception as exc:
                    logger.warning(
                        f"StreamManager: failed to flush {len(batch)} log(s) "
                        f"for session {state.session_id}, will retry: {exc!r}"
                    )
                    await self._release_logs(state)
                    return
                del state.buffer[: len(batch)]
                state.posted_event_id = batch[-1][0]
                logger.debug(
                    f"StreamManager: flushed {len(batch)} log(s) "
                    f"for session {state.session_id} to run {state.run.id}"
                )
                await self._mark_logs(
                    state,
                    (
                        LiveLogsStatus.STREAMING
                        if state.connected
                        else LiveLogsStatus.PARTIAL
                    ),
                )

    async def _flush_loop(self) -> None:
        """Periodically flush all active session buffers."""
        while not self._shutdown.is_set():
            try:
                await asyncio.sleep(self._flush_interval)
            except asyncio.CancelledError:
                break
            for state in list(self._sessions.values()):
                await self._flush(state)
                await asyncio.sleep(0)


_manager: StreamManager | None = None


async def reattach_active_sessions(manager: StreamManager) -> None:
    """Re-attach streams for sessions that were tracked before a pod restart.

    Scans all active (``running`` / ``rescheduling``) Anthropic sessions for a
    ``portExternalRunId`` metadata key written by :class:`TriggerAgentExecutor`.
    For each match the corresponding Port run is looked up; if it is still in
    progress and is a :class:`WorkflowNodeRun`, the stream is re-attached.
    Best-effort: individual failures are logged and never block startup.
    """
    logger.info("StreamManager: scanning active sessions for reattachment")
    count = 0
    try:
        client = create_anthropic_client()
        async for batch in client.list_active_sessions(limit=manager.max_concurrent):
            for session in batch:
                external_id = session.metadata.get("portExternalRunId")
                if not external_id:
                    continue
                try:
                    run = await ocean.port_client.find_run_by_external_id(external_id)
                    if run is None or not ocean.port_client.is_run_in_progress(run):
                        continue
                    marker = session.metadata.get(LIVE_LOGS_METADATA_KEY)
                    if await manager.track(
                        session.id,
                        run,
                        after_event_id=partial_position(marker, run.id),
                    ):
                        count += 1
                except Exception as exc:
                    logger.warning(
                        f"StreamManager: failed to reattach session {session.id} "
                        f"(external_id={external_id!r}): {exc!r}"
                    )
    except Exception as exc:
        logger.warning(f"StreamManager: session scan for reattachment failed: {exc!r}")
    logger.info(f"StreamManager: reattached {count} session(s)")


def get_stream_manager() -> StreamManager:
    """Return the global :class:`StreamManager`, creating it on first call.

    Configuration is read from ``ocean.integration_config`` once at
    initialisation time.  Call ``await get_stream_manager().start()`` from
    ``on_start()`` to launch the background flush loop.
    """
    global _manager
    if _manager is None:
        config = ocean.integration_config
        _manager = StreamManager(
            max_concurrent=int(config.get("max_concurrent_session_streams", 10)),
            flush_interval=float(config.get("flush_interval_seconds", 5.0)),
            flush_batch_size=int(config.get("flush_batch_size", 25)),
        )
    return _manager
