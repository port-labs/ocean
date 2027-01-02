import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator
from itertools import batched
from typing import TypeVar

from loguru import logger
from pydantic import TypeAdapter, ValidationError

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.actions.a2a import cap_text
from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.agent_usage.exporter import (
    AGENT_ACTIVITY_ENDPOINT,
    list_agent_links,
    read_agent_activity,
)
from litellm.core.exporters.agent_usage.models import AgentLink
from litellm.core.exporters.daily_activity import failing_fields
from litellm.core.exporters.model_cost.exporter import (
    DAILY_ACTIVITY_ENDPOINT,
    date_range,
)
from litellm.core.exporters.session.models import (
    SessionMessage,
    SpendLog,
    SpendLogPage,
    SpendLogParams,
    SpendLogTextParams,
    StoredRequest,
    StoredText,
    UserActivityParams,
)
from litellm.core.exporters.session.options import ListSessionOptions
from litellm.helpers.exceptions import LitellmResponseError, MissingScopeError

SPEND_LOGS_ENDPOINT = "spend/logs/v2"
SPEND_LOG_TEXT_ENDPOINT = "spend/logs"
SPEND_LOGS_PAGE_SIZE = 1000
ACCESS_CHECK_USER_ID = "port-ocean-access-check"
SESSION_BATCH_SIZE = 100
MAX_CONCURRENT_TEXT_READS = 10
MAX_TEXT_CHARACTERS = 30_000
MAX_SESSION_TEXT_BYTES = 400_000

T = TypeVar("T")

_PAGE = TypeAdapter(SpendLogPage)
_TEXT_ROWS = TypeAdapter(list[StoredText])


class SessionExporter(AbstractExporter[ListSessionOptions]):
    async def get_resources(
        self, options: ListSessionOptions
    ) -> AsyncIterator[list[RAW_ITEM]]:
        await self._check_key_has_admin_view()
        activity = await read_agent_activity(self.client, options.lookback_days)
        for day in activity.results:
            if day.metrics.api_requests and not day.breakdown.models:
                raise LitellmResponseError(
                    f"LiteLLM reported requests on {day.date} from "
                    f"{AGENT_ACTIVITY_ENDPOINT} but no models. Check the proxy version."
                )
        agents = await list_agent_links(self.client, options.agent_filters)
        models = {
            model
            for day in activity.results
            for model in day.breakdown.models
            if model.startswith("a2a_agent/")
        }
        logs: dict[str, SpendLog] = {}
        for model in models:
            async for page in self._pages(model, options.lookback_days):
                logs |= {log.request_id: log for log in page if log.model_group}
        sessions: defaultdict[str, list[SpendLog]] = defaultdict(list)
        for log in sorted(
            logs.values(), key=lambda log: (log.start_time, log.request_id)
        ):
            sessions[log.session_id or log.request_id].append(log)

        for batch in batched(sessions.items(), SESSION_BATCH_SIZE):
            records = [
                _session_record(session_id, session_logs, agents)
                for session_id, session_logs in batch
            ]
            if options.include_content:
                reads = asyncio.Semaphore(MAX_CONCURRENT_TEXT_READS)
                texts = await asyncio.gather(
                    *(self._messages(*session, reads) for session in batch)
                )
                for record, messages in zip(records, texts):
                    record["messages"] = messages
            yield records

    async def _check_key_has_admin_view(self) -> None:
        """Stop the sync unless the key can read every user's spend logs.

        The proxy answers a limited key with its own rows, or none, and no error,
        so the resync would delete every other session. This route answers a query
        for another user only when the key has admin view, and otherwise with a
        403. The spend log routes do not refuse an organization admin.
        """
        today, _ = date_range(1)
        try:
            await self.client.send_api_request(
                DAILY_ACTIVITY_ENDPOINT,
                params=UserActivityParams(
                    start_date=today, end_date=today, user_id=ACCESS_CHECK_USER_ID
                ).model_dump(mode="json"),
            )
        except MissingScopeError:
            logger.error(
                "LiteLLM sessions were not synced, because the key may see only some "
                "of them. Use a proxy admin or proxy admin viewer key, and if it has "
                "allowed_routes, include /{}.",
                DAILY_ACTIVITY_ENDPOINT,
            )
            raise

    async def _pages(
        self, model: str, lookback_days: int
    ) -> AsyncIterator[list[SpendLog]]:
        start, end = date_range(lookback_days)
        page_number = 1
        while True:
            payload = await self.client.send_api_request(
                SPEND_LOGS_ENDPOINT,
                params=SpendLogParams(
                    model=model,
                    start_date=start.isoformat(),
                    end_date=f"{end.isoformat()} 23:59:59",
                    page=page_number,
                    page_size=SPEND_LOGS_PAGE_SIZE,
                ).model_dump(),
            )
            page = _parse(_PAGE, payload, SPEND_LOGS_ENDPOINT).data
            yield page
            if len(page) < SPEND_LOGS_PAGE_SIZE:
                return
            page_number += 1

    async def _messages(
        self, session_id: str, logs: list[SpendLog], reads: asyncio.Semaphore
    ) -> list[RAW_ITEM]:
        """Read the newest messages first, and stop when the session is full."""
        kept: list[SessionMessage] = []
        size = 0
        for newest in batched(reversed(logs), MAX_CONCURRENT_TEXT_READS):
            for message in await asyncio.gather(
                *(self._message(log, reads) for log in newest)
            ):
                size += len(message.model_dump_json().encode())
                if size > MAX_SESSION_TEXT_BYTES:
                    logger.warning(
                        "Left out the {} oldest messages of LiteLLM session {} because "
                        "the session is too large for one Port entity",
                        len(logs) - len(kept),
                        session_id,
                    )
                    return _dump(kept)
                kept.append(message)
        return _dump(kept)

    async def _message(self, log: SpendLog, reads: asyncio.Semaphore) -> SessionMessage:
        async with reads:
            payload = await self.client.send_api_request(
                SPEND_LOG_TEXT_ENDPOINT,
                params=SpendLogTextParams(request_id=log.request_id).model_dump(),
            )
        rows = _parse(_TEXT_ROWS, payload, SPEND_LOG_TEXT_ENDPOINT)
        if not rows:
            logger.debug("LiteLLM has no stored row for request {}", log.request_id)
            return SessionMessage(sent_at=log.start_time)
        result = rows[0].response.result
        return SessionMessage(
            sent_at=log.start_time,
            prompt=_prompt(log.request_id, rows[0].proxy_server_request),
            reply=(
                (cap_text(result.text, MAX_TEXT_CHARACTERS) or None) if result else None
            ),
            state=result.state if result else None,
        )


def _parse(adapter: TypeAdapter[T], payload: object, endpoint: str) -> T:
    try:
        return adapter.validate_python(payload)
    except ValidationError as error:
        raise LitellmResponseError(
            f"LiteLLM returned unexpected spend logs from {endpoint} at "
            f"{failing_fields(error)}. Check the proxy version."
        ) from None


def _prompt(request_id: str, stored_request: object) -> str | None:
    try:
        request = StoredRequest.model_validate(stored_request)
    except ValidationError as error:
        logger.warning(
            "Left the prompt of LiteLLM request {} empty because its stored message "
            "is malformed at {}",
            request_id,
            failing_fields(error),
        )
        return None
    return cap_text(request.params.message.text, MAX_TEXT_CHARACTERS, "prompt") or None


def _dump(newest_first: list[SessionMessage]) -> list[RAW_ITEM]:
    return [message.model_dump(mode="json") for message in reversed(newest_first)]


def _session_record(
    session_id: str, logs: list[SpendLog], agents: dict[str, AgentLink]
) -> RAW_ITEM:
    return {
        "session_id": session_id,
        "agent_ids": [
            agent_id
            for agent_id in dict.fromkeys(log.agent_id for log in logs)
            if agent_id in agents and agents[agent_id].in_catalog
        ],
        "status": logs[-1].status,
        "started_at": logs[0].start_time.isoformat(),
        "updated_at": max(log.end_time for log in logs).isoformat(),
        "request_count": len(logs),
        "failed_request_count": sum(log.status == "failure" for log in logs),
        "prompt_tokens": sum(log.prompt_tokens for log in logs),
        "completion_tokens": sum(log.completion_tokens for log in logs),
        "spend": sum(log.spend for log in logs),
    }
