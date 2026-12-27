import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from loguru import logger
from pydantic import ValidationError
from port_ocean.helpers.retry import SKIP_RETRY_EXTENSION_KEY
from port_ocean.utils.async_http import http_async_client

from gcp_core.actions.exceptions import (
    AgentGoneError,
    AgentRuntimeError,
    TaskNotFoundError,
    error_message,
)
from gcp_core.actions.models import (
    A2AProtocol,
    AgentReply,
    AgentRuntimeEngine,
    AgentSession,
    ConversationTurn,
)
from gcp_core.helpers.ratelimiter.fixed_window import FixedWindowLimiter
from gcp_core.search.paginated_query import DEFAULT_REQUEST_TIMEOUT

AGENT_TURN_TIMEOUT = 600.0

OPERATION_POLL_SECONDS = 1.0

TASK_FIND_ATTEMPTS = 15
TASK_FIND_SECONDS = 1

ENGINE_NOT_FOUND_REASON = "REASONING_ENGINE_NOT_FOUND"

DEFAULT_EVENT_COUNT = 100

QUERY_ENDPOINT = ":query"
STREAM_QUERY_ENDPOINT = ":streamQuery"

AIPLATFORM_HOST = "aiplatform.googleapis.com"
GLOBAL_LOCATION = "global"

NOT_SENT_ERRORS = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)


def _api_url(name: str, path: str) -> str:
    """Address a path on the regional host the agent runtime is served from."""
    location = name.split("/")[3]
    host = (
        AIPLATFORM_HOST
        if location == GLOBAL_LOCATION
        else f"{location}-{AIPLATFORM_HOST}"
    )
    return f"https://{host}/v1beta1/{path}"


def _base_url(name: str) -> str:
    return _api_url(name, name)


def _check(response: httpx.Response, doing: str, names_task: bool) -> None:
    """Turn an HTTP failure into an action error carrying the upstream message."""
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        kind = AgentRuntimeError
        if response.status_code == httpx.codes.NOT_FOUND:
            if ENGINE_NOT_FOUND_REASON in response.text:
                kind = AgentGoneError
            elif names_task:
                kind = TaskNotFoundError
        raise kind.from_response(response, f"Could not {doing}") from error


def parse_answer[T](parse: Callable[[], T], answered: str) -> T:
    """Turn an answer that cannot be read into an action error."""
    try:
        return parse()
    except (ValidationError, json.JSONDecodeError) as error:
        raise AgentRuntimeError(
            f"{answered} with an unexpected response: {error}"
        ) from error


async def _request(
    method: str,
    url: str,
    token: str,
    doing: str,
    *,
    names_task: bool = False,
    headers: dict[str, str] | None = None,
    **options: Any,
) -> dict[str, Any]:
    """Make any call but the send, giving every failure a reason."""
    try:
        response = await http_async_client.request(
            method,
            url,
            headers={"Authorization": f"Bearer {token}", **(headers or {})},
            timeout=DEFAULT_REQUEST_TIMEOUT,
            **options,
        )
    except httpx.TransportError as error:
        reason = (
            f"no answer within {DEFAULT_REQUEST_TIMEOUT:g} seconds"
            if isinstance(error, httpx.TimeoutException)
            else f"the connection failed ({str(error) or type(error).__name__})"
        )
        if method == "GET" or isinstance(error, NOT_SENT_ERRORS):
            raise AgentRuntimeError(f"Could not {doing}: {reason}") from error
        raise AgentRuntimeError(
            f"The call to {doing} was sent, but whether it took effect is unknown: {reason}"
        ) from error
    _check(response, doing, names_task)

    body = parse_answer(response.json, f"Agent runtime answered the request to {doing}")
    if not isinstance(body, dict):
        raise AgentRuntimeError(
            f"Agent runtime answered the request to {doing} with an unexpected response"
        )
    return body


async def until_found[T](call: Callable[[], Awaitable[T]]) -> T:
    """Repeat a call that names a task until it reaches a copy of the agent that holds it."""
    for _ in range(TASK_FIND_ATTEMPTS - 1):
        try:
            return await call()
        except TaskNotFoundError as error:
            logger.debug(f"{error}. Trying again in {TASK_FIND_SECONDS} second(s)")
            await asyncio.sleep(TASK_FIND_SECONDS)
    try:
        return await call()
    except TaskNotFoundError as error:
        raise AgentRuntimeError(
            f"{error} (after {TASK_FIND_ATTEMPTS} attempts)"
        ) from error


async def read_engine(name: str, token: str) -> AgentRuntimeEngine:
    """Read an agent runtime, whose methods can change on redeployment."""
    engine = await _request(
        "GET", _base_url(name), token, f"read agent runtime '{name}'"
    )
    return parse_answer(
        lambda: AgentRuntimeEngine.model_validate(engine),
        f"Agent runtime '{name}' answered its own read",
    )


async def read_task(
    name: str, task_id: str, token: str, a2a: A2AProtocol
) -> AgentReply:
    """Read an A2A task."""
    url = f"{_base_url(name)}{a2a.path}/tasks/{task_id}"
    task = await _request(
        "GET",
        url,
        token,
        f"read task {task_id} on agent runtime '{name}'",
        names_task=True,
        headers=a2a.headers,
    )
    return parse_answer(
        lambda: AgentReply.from_task(task),
        f"Agent runtime '{name}' answered task {task_id}",
    )


async def cancel_task(
    name: str, task_id: str, token: str, a2a: A2AProtocol
) -> AgentReply:
    """Cancel an A2A task, never retried because the agent refuses a second cancel."""
    url = f"{_base_url(name)}{a2a.path}/tasks/{task_id}:cancel"
    await _count_call(name, A2A_POST_QUOTA)
    task = await _request(
        "POST",
        url,
        token,
        f"cancel task {task_id} on agent runtime '{name}'",
        names_task=True,
        headers=a2a.headers,
        json={},
    )
    return parse_answer(
        lambda: AgentReply.from_task(task),
        f"Agent runtime '{name}' answered the cancel of task {task_id}",
    )


async def read_session(name: str, session_id: str, token: str) -> AgentSession:
    """Read one session."""
    url = _api_url(name, f"{name}/sessions/{session_id}")
    session = await _request(
        "GET", url, token, f"read session {session_id} on agent runtime '{name}'"
    )
    return parse_answer(
        lambda: AgentSession.model_validate(session),
        f"Agent runtime '{name}' answered session {session_id}",
    )


async def _await_operation(
    name: str, operation: dict[str, Any], token: str, doing: str
) -> dict[str, Any] | None:
    """Wait for a long-running operation and return what it produced."""
    operation_name = operation.get("name")
    if not operation_name:
        raise AgentRuntimeError(
            f"The call to {doing} was accepted, but whether it took effect is unknown: "
            f"no operation was returned"
        )

    url = _api_url(name, str(operation_name))
    try:
        async with asyncio.timeout(DEFAULT_REQUEST_TIMEOUT):
            while not operation.get("done"):
                await asyncio.sleep(OPERATION_POLL_SECONDS)
                operation = await _request("GET", url, token, "check on it")
    except TimeoutError as error:
        raise AgentRuntimeError(
            f"The call to {doing} was accepted, but did not finish within "
            f"{DEFAULT_REQUEST_TIMEOUT:g} seconds"
        ) from error
    except AgentRuntimeError as error:
        raise AgentRuntimeError(
            f"The call to {doing} was accepted, but whether it took effect is unknown: {error}"
        ) from error

    reported = error_message(operation)
    if reported:
        raise AgentRuntimeError(f"Could not {doing}: {reported}")
    result = operation.get("response")
    return dict(result) if isinstance(result, dict) else None


async def delete_session(name: str, session_id: str, token: str) -> None:
    """Close a session, never retried because a second close fails."""
    doing = f"close session {session_id} on agent runtime '{name}'"
    operation = await _request(
        "DELETE",
        _api_url(name, f"{name}/sessions/{session_id}"),
        token,
        doing,
        extensions={SKIP_RETRY_EXTENSION_KEY: True},
    )
    await _await_operation(name, operation, token, doing)


async def read_session_events(
    name: str,
    session_id: str,
    wanted: int,
    order_by: str | None,
    token: str,
) -> tuple[list[dict[str, Any]], bool]:
    """Read up to `wanted` events, and say whether the listing was read to its end."""
    url = f"{_base_url(name)}/sessions/{session_id}/events"
    events: list[dict[str, Any]] = []
    page_token: str | None = None
    page = 0

    async with asyncio.timeout(DEFAULT_REQUEST_TIMEOUT):
        while True:
            params: dict[str, Any] = {"pageSize": wanted - len(events)}
            if order_by:
                params["orderBy"] = order_by
            if page_token:
                params["pageToken"] = page_token

            body = await _request(
                "GET",
                url,
                token,
                f"read session {session_id} on agent runtime '{name}'",
                params=params,
            )
            page += 1

            read = body.get("sessionEvents") or []
            events.extend(read)
            page_token = body.get("nextPageToken")

            if not read and page_token:
                logger.warning(
                    f"The events listing for session {session_id} offered another page after an "
                    f"empty one, so it was stopped at {len(events)} events"
                )
                return events, False

            if not page_token or len(events) >= wanted:
                logger.debug(
                    f"Read {len(events)} events from session {session_id} over {page} page(s)"
                )
                return events[:wanted], not page_token


A2A_POST_QUOTA = "A2AAgentPostRequestsPerMinutePerProjectPerRegion"
QUERY_QUOTA = "QueryReasoningEngineRequestsPerMinutePerProjectPerRegion"

_LIMITERS: dict[tuple[str, str, str], FixedWindowLimiter] = {}


async def _limiter_for(quota_id: str, project: str, region: str) -> FixedWindowLimiter:
    """Get the shared limiter, importing the quotas late because they read Ocean's config."""
    from gcp_core.helpers.ratelimiter.overrides import (
        A2AAgentPostRequestsPerMinutePerRegion,
        QueryReasoningEngineRequestsPerMinutePerRegion,
    )

    key = (quota_id, project, region)
    if key in _LIMITERS:
        return _LIMITERS[key]
    quotas = {
        A2A_POST_QUOTA: A2AAgentPostRequestsPerMinutePerRegion,
        QUERY_QUOTA: QueryReasoningEngineRequestsPerMinutePerRegion,
    }
    limiter = await quotas[quota_id]().limiter(project)
    return _LIMITERS.setdefault(key, limiter)


def _quota_for(endpoint: str) -> str:
    """Name the quota an endpoint counts against."""
    queries = (QUERY_ENDPOINT, STREAM_QUERY_ENDPOINT)
    return QUERY_QUOTA if endpoint in queries else A2A_POST_QUOTA


async def _count_call(name: str, quota_id: str) -> None:
    """Count a call against its quota without waiting."""
    project, region = name.split("/")[1], name.split("/")[3]
    await (await _limiter_for(quota_id, project, region)).record()


async def seconds_until_quota(name: str, quota_ids: tuple[str, ...]) -> float:
    """How long until all of these quotas have room."""
    project, region = name.split("/")[1], name.split("/")[3]
    waits = [
        await limiter.seconds_until_available()
        for quota_id in quota_ids
        if (limiter := _LIMITERS.get((quota_id, project, region)))
    ]
    return max(waits, default=0.0)


async def send_message(
    name: str,
    endpoint: str,
    payload: dict[str, Any],
    token: str,
    timeout: float,
    via: str,
    names_task: bool = False,
    headers: dict[str, str] | None = None,
) -> tuple[str, float]:
    """Send a prompt, never retried because that would run the agent twice."""
    await _count_call(name, _quota_for(endpoint))
    logger.debug(f"Sending a prompt to agent runtime {name!r} via {endpoint!r}")
    deadline = asyncio.get_running_loop().time() + timeout
    try:
        async with asyncio.timeout_at(deadline):
            response = await http_async_client.post(
                f"{_base_url(name)}{endpoint}",
                headers={"Authorization": f"Bearer {token}", **(headers or {})},
                json=payload,
                timeout=httpx.Timeout(timeout, connect=DEFAULT_REQUEST_TIMEOUT),
            )
    except NOT_SENT_ERRORS as error:
        raise AgentRuntimeError(
            f"Could not connect to agent runtime '{name}', so the prompt was not sent"
        ) from error
    except (TimeoutError, httpx.TimeoutException) as error:
        raise AgentRuntimeError(
            f"Agent runtime '{name}' did not answer via {via} within {timeout:g} second(s). It "
            f"may still be working on the prompt."
        ) from error
    except httpx.TransportError as error:
        raise AgentRuntimeError(
            f"The connection to agent runtime '{name}' via {via} was lost before it answered "
            f"({str(error) or type(error).__name__}). It may still be working on the prompt."
        ) from error
    _check(
        response,
        f"send a prompt to agent runtime '{name}' via {via}",
        names_task,
    )
    return response.text, deadline


async def open_session(name: str, user_id: str, token: str) -> str:
    """Open a session for a user and return its id."""
    doing = f"open a session on agent runtime '{name}'"
    operation = await _request(
        "POST", f"{_base_url(name)}/sessions", token, doing, json={"userId": user_id}
    )
    session = await _await_operation(name, operation, token, doing)
    opened = parse_answer(
        lambda: AgentSession.model_validate(session or {}),
        f"Agent runtime '{name}' opened a session and described it",
    ).session_id
    if not opened:
        raise AgentRuntimeError(
            f"A session was opened on agent runtime '{name}', but no id was returned"
        )

    logger.info(f"Opened session {opened} on agent runtime {name}")
    return opened


async def read_conversation(
    name: str,
    session_id: str,
    wanted: int,
    token: str,
) -> tuple[list[ConversationTurn], bool]:
    """Read the latest turns of a session, oldest first, and whether that is all of them."""
    events, complete = await read_session_events(
        name, session_id, wanted, "timestamp desc", token
    )

    turns = parse_answer(
        lambda: [ConversationTurn.from_event(event) for event in events],
        f"Agent runtime '{name}' answered the conversation in session {session_id}",
    )

    if not turns and not complete:
        raise AgentRuntimeError(
            f"The conversation in session {session_id} on agent runtime '{name}' could not be "
            "read: no turns were returned"
        )

    turns.reverse()

    logger.info(
        f"Read {len(turns)} turns from session {session_id} on agent runtime {name}"
    )
    return turns, complete
