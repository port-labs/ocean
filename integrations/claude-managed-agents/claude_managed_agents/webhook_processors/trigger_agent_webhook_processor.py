import asyncio
from datetime import datetime
from typing import Any, Literal

from anthropic.types.beta import (
    BetaManagedAgentsSessionUsageEvent,
    BetaWebhookSessionIdledEventData,
    BetaWebhookSessionStatusIdledEventData,
    BetaWebhookSessionStatusTerminatedEventData,
    UnwrapWebhookEvent,
)
from anthropic.types.beta.beta_managed_agents_session_usage import (
    BetaManagedAgentsSessionUsage,
)
from anthropic.types.beta.beta_managed_agents_session import BetaManagedAgentsSession
from anthropic.types.beta.sessions.beta_managed_agents_agent_message_event import (
    BetaManagedAgentsAgentMessageEvent,
)
from anthropic.types.beta.sessions.beta_managed_agents_session_error_event import (
    BetaManagedAgentsSessionErrorEvent,
)
from anthropic.types.beta.sessions.beta_managed_agents_session_event import (
    BetaManagedAgentsSessionEvent,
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
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.abstract_webhook_processor import (
    WebhookProcessorType,
)
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)
from port_ocean.core.models import WorkflowNodeRun

from claude_managed_agents.actions.types import TriggerAgentSessionOutput
from claude_managed_agents.actions.utils import (
    LIVE_LOGS_METADATA_KEY,
    LOG_EVENT_TYPES,
    LiveLogsStatus,
    build_external_id,
    build_session_link,
    live_logs_marker,
    post_interaction_logs,
    unposted_events,
)
from claude_managed_agents.clients.client_factory import create_anthropic_client
from claude_managed_agents.stream_manager import get_stream_manager
from claude_managed_agents.webhook_processors.abstract_webhook_processor import (
    AbstractAnthropicWebhookProcessor,
)

LogLevel = Literal["INFO", "WARN", "ERROR", "DEBUG"]

# SDK models for the terminal session webhook `data` payloads this processor handles
# (matches `_TERMINAL_SESSION_WEBHOOK_TYPES` / `should_process_event`).
TerminalSessionWebhookData = (
    BetaWebhookSessionIdledEventData
    | BetaWebhookSessionStatusIdledEventData
    | BetaWebhookSessionStatusTerminatedEventData
)

_TERMINAL_SESSION_WEBHOOK_DATA = (
    BetaWebhookSessionIdledEventData,
    BetaWebhookSessionStatusIdledEventData,
    BetaWebhookSessionStatusTerminatedEventData,
)

SESSION_SUCCESS_WEBHOOK_DATA = (
    BetaWebhookSessionIdledEventData,
    BetaWebhookSessionStatusIdledEventData,
)

_INTERACTION_EVENT_TYPES = [*LOG_EVENT_TYPES, "session.status_idle"]

# How long to wait for a live stream, one second at a time, before posting the logs here.
_LIVE_LOGS_WAIT_ATTEMPTS = 10

_TERMINAL_SESSION_WEBHOOK_TYPES = {
    "session.idled",
    "session.status_idled",
    "session.status_terminated",
}

# Status labels for terminal session webhooks, shown on the Port run.
# Keep every label to two words at most so it stays readable in Port's UI.
SESSION_COMPLETED_STATUS_LABEL = "Session completed"
SESSION_FAILED_STATUS_LABEL = "Session failed"


class TriggerAgentWebhookProcessor(AbstractAnthropicWebhookProcessor):
    """Reports `trigger_agent` node-run status from session webhooks.

    Session webhooks are thin status pings. When a session reaches a terminal
    state, the matching Port run (correlated by external id) is completed with
    success or failure. The interaction's log lines are written to the run,
    unless the live stream already posted them.
    """

    @staticmethod
    def _session_error_log_level(
        error_event: BetaManagedAgentsSessionErrorEvent,
    ) -> LogLevel:
        """Transient errors the server is still retrying are warnings, not hard failures."""
        if error_event.error.retry_status.type == "retrying":
            return "WARN"
        return "ERROR"

    @staticmethod
    def _format_session_error(
        error_event: BetaManagedAgentsSessionErrorEvent,
    ) -> tuple[LogLevel, str]:
        level = TriggerAgentWebhookProcessor._session_error_log_level(error_event)
        return (
            level,
            f"Session error ({error_event.error.type}): {error_event.error.message}",
        )

    @staticmethod
    def _is_failure_event(event: BetaManagedAgentsSessionEvent) -> bool:
        """Whether the session idle ``stop_reason`` marks the interaction as failed."""
        if isinstance(event, BetaManagedAgentsSessionStatusIdleEvent):
            return event.stop_reason.type == "retries_exhausted"
        return False

    @staticmethod
    def _last_error_log_message(entries: list[tuple[LogLevel, str]]) -> str | None:
        last_error: str | None = None
        for level, message in entries:
            if level == "ERROR":
                last_error = message
        return last_error

    @staticmethod
    def _extract_agent_message_text(event: BetaManagedAgentsAgentMessageEvent) -> str:
        parts: list[str] = []
        for block in event.content:
            if isinstance(block, BetaManagedAgentsTextBlock):
                parts.append(block.text)
        return "\n".join(parts)

    @classmethod
    def get_processor_type(cls) -> WebhookProcessorType:
        return WebhookProcessorType.ACTION

    async def should_process_event(self, event: WebhookEvent) -> bool:
        return self.get_event_type(event.payload) in _TERMINAL_SESSION_WEBHOOK_TYPES

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        return []

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig | None
    ) -> WebhookEventRawResults:
        webhook_event = UnwrapWebhookEvent.model_validate(payload)
        webhook_time = webhook_event.created_at
        data = webhook_event.data
        if not isinstance(data, _TERMINAL_SESSION_WEBHOOK_DATA):
            logger.warning(
                f"Ignoring unexpected webhook data type {type(data).__name__} "
                f"(event type {getattr(data, 'type', None)!r})"
            )
            return WebhookEventRawResults(
                updated_raw_results=[], deleted_raw_results=[]
            )
        session_id = data.id

        anchor = await self._find_anchor_user_message(session_id, webhook_time)
        if anchor is None:
            logger.warning(
                f"No user message found before webhook time for session {session_id}"
            )
            return WebhookEventRawResults(
                updated_raw_results=[], deleted_raw_results=[]
            )

        external_id = build_external_id(session_id, anchor.id)
        run = await ocean.port_client.find_run_by_external_id(external_id)
        if not (
            run
            and ocean.port_client.is_run_in_progress(run)
            and run.execution_properties.get("reportSessionStatus", False)
        ):
            return WebhookEventRawResults(
                updated_raw_results=[], deleted_raw_results=[]
            )

        if run.execution_properties.get("sessionId"):
            idle_search_before = (
                anchor.processed_at
                if isinstance(anchor.processed_at, datetime)
                else webhook_time
            )
            prior_idle_time = await self._find_prior_idle_time(
                session_id, idle_search_before
            )
        else:
            # A freshly created session
            prior_idle_time = None

        events = await self._fetch_interaction_events(
            session_id, prior_idle_time, webhook_time
        )
        interaction_failed, log_entries = self._detect_failure_and_log_entries(events)
        last_error = self._last_error_log_message(log_entries)

        # Port accepts no logs after the run is completed, so let the live stream finish first.
        await self._wait_for_live_logs(session_id, run.id)
        # A stream in this process posts what it holds, and updates its mark.
        await get_stream_manager().untrack(session_id, run.id)

        session = await self._fetch_session(session_id)
        marker = session.metadata.get(LIVE_LOGS_METADATA_KEY) if session else None
        await post_interaction_logs(run, unposted_events(events, marker, run.id))

        webhook_succeeded = isinstance(data, SESSION_SUCCESS_WEBHOOK_DATA)
        success = webhook_succeeded and not interaction_failed

        extra_output: dict[str, Any] = {}
        if success:
            response = self._extract_last_agent_response(
                events,
                prior_idle_time=prior_idle_time,
                anchor_processed_at=anchor.processed_at,
            )
            if response is not None:
                extra_output["response"] = response
        elif not success and last_error is not None:
            extra_output["error"] = last_error

        extra_output.update(
            (
                await self._build_standard_completion_output(
                    session, session_id, data, baseline_before=anchor.processed_at
                )
            ).model_dump()
        )

        logger.info(
            f"Reporting run {run.id} as {'success' if success else 'failure'} "
            f"from session webhook {data.type}",
            run_id=run.id,
            session_id=session_id,
        )
        if extra_output and isinstance(run, WorkflowNodeRun):
            run.output.update(extra_output)
        await ocean.port_client.report_run_completed(
            run,
            success,
            status_label=(
                SESSION_COMPLETED_STATUS_LABEL
                if success
                else SESSION_FAILED_STATUS_LABEL
            ),
        )

        return WebhookEventRawResults(updated_raw_results=[], deleted_raw_results=[])

    async def _fetch_session(self, session_id: str) -> BetaManagedAgentsSession | None:
        try:
            return await create_anthropic_client().get_session(session_id)
        except Exception as error:
            logger.warning(f"Failed to fetch session {session_id}: {error}")
            return None

    async def _wait_for_live_logs(self, session_id: str, run_id: str) -> None:
        streaming = live_logs_marker(LiveLogsStatus.STREAMING, run_id)
        session = await self._fetch_session(session_id)
        for _ in range(_LIVE_LOGS_WAIT_ATTEMPTS):
            if (
                session is None
                or session.metadata.get(LIVE_LOGS_METADATA_KEY) != streaming
            ):
                break
            await asyncio.sleep(1)
            session = await self._fetch_session(session_id)

    async def _build_standard_completion_output(
        self,
        session: BetaManagedAgentsSession | None,
        session_id: str,
        webhook_data: TerminalSessionWebhookData,
        *,
        baseline_before: datetime | None,
    ) -> TriggerAgentSessionOutput:
        """Session URL plus this trigger's usage delta from a best-effort retrieve."""
        client = create_anthropic_client()
        session_url = build_session_link(
            client.get_console_host(), webhook_data.workspace_id, session_id
        )

        if session is None:
            return TriggerAgentSessionOutput(url=session_url)

        baseline = (
            await self._find_baseline_usage(session_id, baseline_before)
            if baseline_before is not None
            else None
        )
        return TriggerAgentSessionOutput.from_session(
            url=session_url,
            session=session,
            baseline_usage=baseline,
        )

    async def _find_baseline_usage(
        self, session_id: str, before: datetime
    ) -> BetaManagedAgentsSessionUsage | None:
        """Prior cumulative ``session.usage`` for relative cost/tokens.

        ``session.usage`` is emitted just before each idle. The last snapshot
        strictly before this turn's user message is the baseline; the current
        retrieve is the new cumulative total. First turn has no prior snapshot.
        """
        try:
            client = create_anthropic_client()
            async for batch in client.get_session_events(
                session_id,
                types=["session.usage"],
                order="desc",
                created_at_lt=before,
                limit=1,
            ):
                event = batch[0]
                if not isinstance(event, BetaManagedAgentsSessionUsageEvent):
                    logger.warning(
                        f"Expected session.usage event for session {session_id}, "
                        f"got {event.type}"
                    )
                    return None
                return BetaManagedAgentsSessionUsage.model_validate(
                    event.usage, from_attributes=True
                )
        except Exception as error:
            logger.warning(
                f"Failed to fetch prior session.usage for {session_id} "
                f"(reporting cumulative usage): {error}"
            )
        else:
            logger.info(
                f"No prior session.usage before {before.isoformat()} for "
                f"session {session_id}; treating usage as first-turn totals"
            )

        return None

    async def _find_anchor_user_message(
        self, session_id: str, webhook_time: datetime
    ) -> BetaManagedAgentsUserMessageEvent | None:
        client = create_anthropic_client()
        async for batch in client.get_session_events(
            session_id,
            types=["user.message"],
            order="desc",
            created_at_lt=webhook_time,
            limit=1,
        ):
            event = batch[0]
            if isinstance(event, BetaManagedAgentsUserMessageEvent):
                return event
            logger.warning(
                f"Expected user.message anchor for session {session_id}, got {event.type}"
            )
            return None
        return None

    async def _find_prior_idle_time(
        self, session_id: str, before: datetime
    ) -> datetime | None:
        """Return ``processed_at`` of the last idle event strictly before ``before``."""
        client = create_anthropic_client()
        async for batch in client.get_session_events(
            session_id,
            types=["session.status_idle"],
            order="desc",
            created_at_lt=before,
            limit=1,
        ):
            event = batch[0]
            if not isinstance(event, BetaManagedAgentsSessionStatusIdleEvent):
                logger.warning(
                    f"Expected session.status_idle for session {session_id}, "
                    f"got {event.type}"
                )
                return None
            processed_at = event.processed_at
            if isinstance(processed_at, datetime):
                return processed_at
            logger.warning(
                f"session.status_idle for session {session_id} has no processed_at"
            )
            return None
        return None

    async def _fetch_interaction_events(
        self,
        session_id: str,
        prior_idle_time: datetime | None,
        webhook_time: datetime,
    ) -> list[BetaManagedAgentsSessionEvent]:
        """Fetch this interaction's errors, idle transitions, and agent messages.

        When a prior ``session.status_idle`` exists, events are scoped with
        ``created_at_gt`` from that idle through ``webhook_time``. On a new
        session with no prior idle, no lower bound is applied. Best-effort: on
        fetch error, an empty list is returned and the run still completes
        without logs or a response.
        """
        list_kwargs: dict[str, Any] = {
            "types": _INTERACTION_EVENT_TYPES,
            "created_at_lte": webhook_time,
            "order": "asc",
        }
        if prior_idle_time is not None:
            list_kwargs["created_at_gt"] = prior_idle_time
        events: list[BetaManagedAgentsSessionEvent] = []
        try:
            client = create_anthropic_client()
            async for batch in client.get_session_events(session_id, **list_kwargs):
                events.extend(batch)
        except Exception as error:
            logger.warning(
                f"Failed to inspect session events for {session_id} "
                f"(completing run anyway): {error}"
            )
            return []
        return events

    def _detect_failure_and_log_entries(
        self, events: list[BetaManagedAgentsSessionEvent]
    ) -> tuple[bool, list[tuple[LogLevel, str]]]:
        """Detect interaction failure and collect session error log entries.

        Success/failure uses only the idle event ``stop_reason`` (via
        ``_is_failure_event``); ``session.error`` is logged but does not
        change the result.
        """
        failed = False
        log_entries: list[tuple[LogLevel, str]] = []
        for event in events:
            if isinstance(event, BetaManagedAgentsSessionErrorEvent):
                log_entries.append(self._format_session_error(event))
            failed = failed or self._is_failure_event(event)
        return failed, log_entries

    def _extract_last_agent_response(
        self,
        events: list[BetaManagedAgentsSessionEvent],
        *,
        prior_idle_time: datetime | None,
        anchor_processed_at: datetime | None,
    ) -> str | None:
        """Return the last agent message text scoped to this interaction.

        Mirrors the fetch's lower bound: events after ``prior_idle_time`` when
        available, otherwise events at or after ``anchor_processed_at`` (the
        combined fetch has no lower bound in that case, so filtering here
        excludes any earlier interaction's agent messages).
        """
        last_response: str | None = None
        for event in events:
            if not isinstance(event, BetaManagedAgentsAgentMessageEvent):
                continue
            if prior_idle_time is None and isinstance(anchor_processed_at, datetime):
                processed_at = event.processed_at
                if not (
                    isinstance(processed_at, datetime)
                    and processed_at >= anchor_processed_at
                ):
                    continue
            text = self._extract_agent_message_text(event)
            if text:
                last_response = text
        return last_response
