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
    AgentReply,
    AgentRuntimeEngine,
    AgentSession,
    ConversationTurn,
)
from gcp_core.helpers.ratelimiter.fixed_window import FixedWindowLimiter
from gcp_core.search.paginated_query import DEFAULT_REQUEST_TIMEOUT

# The send waits for an agent to work; every other call here waits for a page of data.
AGENT_TURN_TIMEOUT = 600.0

OPERATION_POLL_SECONDS = 1.0

TASK_FIND_ATTEMPTS = 15
TASK_FIND_SECONDS = 1

ENGINE_NOT_FOUND_REASON = "REASONING_ENGINE_NOT_FOUND"

# The endpoint's own default.
DEFAULT_EVENT_COUNT = 100

QUERY_ENDPOINT = ":query"
STREAM_QUERY_ENDPOINT = ":streamQuery"
A2A_MESSAGE_SEND_ENDPOINT = "/a2a/v1/message:send"

AIPLATFORM_HOST = "aiplatform.googleapis.com"
GLOBAL_LOCATION = "global"


def _api_url(name: str, path: str) -> str:
    """The engine's resource name carries the region the host is keyed on; `path` is what to
    address on it, which is not always the engine itself."""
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
    """The only place an HTTP failure becomes an action error, so every refusal reaches Port with
    the upstream message in it."""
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
    """The only place an answer that cannot be read becomes an action error. `answered` says who
    answered what."""
    try:
        return parse()
    except (ValidationError, json.JSONDecodeError) as error:
        raise AgentRuntimeError(
            f"{answered} with a shape this action cannot read: {error}"
        ) from error


async def _request(
    method: str,
    url: str,
    token: str,
    doing: str,
    *,
    names_task: bool = False,
    **options: Any,
) -> dict[str, Any]:
    """Every call but the send. A timeout and a dropped connection carry no text of their own, so
    each is given a reason here."""
    try:
        response = await http_async_client.request(
            method,
            url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=DEFAULT_REQUEST_TIMEOUT,
            **options,
        )
    except httpx.TimeoutException as error:
        raise AgentRuntimeError(
            f"Could not {doing}: no answer within {DEFAULT_REQUEST_TIMEOUT:g} seconds"
        ) from error
    except httpx.TransportError as error:
        raise AgentRuntimeError(
            f"Could not {doing}: the connection failed ({str(error) or type(error).__name__})"
        ) from error
    _check(response, doing, names_task)

    body = parse_answer(response.json, f"Agent runtime answered the request to {doing}")
    if not isinstance(body, dict):
        raise AgentRuntimeError(
            f"Agent runtime answered the request to {doing} with {type(body).__name__} rather "
            f"than an object, so there is nothing to read"
        )
    return body


async def until_found[T](call: Callable[[], Awaitable[T]]) -> T:
    """Repeat a call that names a task until it reaches a copy of the agent that holds the task."""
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
            f"{error}. This was the answer to all {TASK_FIND_ATTEMPTS} attempts. If the agent "
            f"keeps its tasks in memory, another copy of it may hold this one, so try again."
        ) from error


async def read_engine(name: str, token: str) -> AgentRuntimeEngine:
    """Read on every call: a redeployment changes the methods an engine publishes."""
    engine = await _request(
        "GET", _base_url(name), token, f"read agent runtime '{name}'"
    )
    return parse_answer(
        lambda: AgentRuntimeEngine.model_validate(engine),
        f"Agent runtime '{name}' answered its own read",
    )


async def read_task(name: str, task_id: str, token: str) -> AgentReply:
    """Read an A2A task. The send wraps its task under `task`; this answers with the task itself."""
    url = f"{_base_url(name)}/a2a/v1/tasks/{task_id}"
    task = await _request(
        "GET",
        url,
        token,
        f"read task {task_id} on agent runtime '{name}'",
        names_task=True,
    )
    return parse_answer(
        lambda: AgentReply.from_task(task),
        f"Agent runtime '{name}' answered task {task_id}",
    )


async def cancel_task(name: str, task_id: str, token: str) -> AgentReply:
    """Cancel an A2A task. Answers with the task, as the read does.

    Never marked `retryable`: the agent refuses a second cancel with a 409 naming the state it
    reached, so a retry would turn a cancel that worked into a reported failure.
    """
    url = f"{_base_url(name)}/a2a/v1/tasks/{task_id}:cancel"
    await _count_call(name, A2A_POST_QUOTA)
    task = await _request(
        "POST",
        url,
        token,
        f"cancel task {task_id} on agent runtime '{name}'",
        names_task=True,
        json={},
    )
    return parse_answer(
        lambda: AgentReply.from_task(task),
        f"Agent runtime '{name}' answered the cancel of task {task_id}",
    )


async def read_session(name: str, session_id: str, token: str) -> AgentSession:
    """One session, addressed directly. Answers with `userId`, so the caller can prove the pair
    rather than infer it from an empty read."""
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
    """Wait for a long-running operation and return what it produced.

    Bounded by the same deadline as the calls it polls, so a service that never finishes does not
    hold an action worker.
    """
    operation_name = operation.get("name")
    if not operation_name:
        raise AgentRuntimeError(
            f"The call to {doing} was accepted, but answered with no operation to wait on, "
            f"so whether it took effect is unknown"
        )

    # The operation names itself by project number where the engine was named by project id.
    url = _api_url(name, str(operation_name))
    try:
        async with asyncio.timeout(DEFAULT_REQUEST_TIMEOUT):
            while not operation.get("done"):
                await asyncio.sleep(OPERATION_POLL_SECONDS)
                operation = await _request("GET", url, token, doing)
    except TimeoutError as error:
        raise AgentRuntimeError(
            f"The call to {doing} was accepted, but did not finish within "
            f"{DEFAULT_REQUEST_TIMEOUT:g} seconds"
        ) from error

    reported = error_message(operation)
    if reported:
        raise AgentRuntimeError(f"Could not {doing}: {reported}")
    result = operation.get("response")
    return dict(result) if isinstance(result, dict) else None


async def delete_session(name: str, session_id: str, token: str) -> None:
    """Close a session. The collection answers with an operation, as the create does."""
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
    """The turns of one conversation, up to `wanted` of them or to the end of the listing.

    `get_session` carries the same events unpaged, unordered and unfiltered. A page may be shorter
    than it was asked for, so the absence of `nextPageToken` ends this rather than a short page.

    Answers with the turns and whether the listing was read to its end, because a listing that
    stops early is not the same as a conversation that is short.
    """
    url = f"{_base_url(name)}/sessions/{session_id}/events"
    events: list[dict[str, Any]] = []
    page_token: str | None = None
    page = 0

    async with asyncio.timeout(DEFAULT_REQUEST_TIMEOUT):
        while True:
            # Only the shortfall, so the last page cannot overshoot.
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
                # Otherwise only the count ends this, and a page adding nothing never reaches it.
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


# The quota ids these calls count against, each granted per project per region.
A2A_POST_QUOTA = "A2AAgentPostRequestsPerMinutePerProjectPerRegion"
QUERY_QUOTA = "QueryReasoningEngineRequestsPerMinutePerProjectPerRegion"

# Held here rather than taken from `register`, whose cache lives in the running event: every
# action run is its own event, so a limiter fetched per run would count from zero each time.
_LIMITERS: dict[tuple[str, str, str], FixedWindowLimiter] = {}
_LIMITERS_LOCK = asyncio.Lock()


async def _limiter_for(quota_id: str, project: str, region: str) -> FixedWindowLimiter:
    """The limiter this project and region count against.

    The quota classes are imported here, not at module scope: `ratelimiter.overrides` reads the
    integration's config as it is imported, which would make this module unimportable before
    Ocean has a context.
    """
    from gcp_core.helpers.ratelimiter.overrides import (
        A2AAgentPostRequestsPerMinutePerRegion,
        QueryReasoningEngineRequestsPerMinutePerRegion,
    )

    key = (quota_id, project, region)
    async with _LIMITERS_LOCK:
        limiter = _LIMITERS.get(key)
        if limiter is None:
            quotas = {
                A2A_POST_QUOTA: A2AAgentPostRequestsPerMinutePerRegion,
                QUERY_QUOTA: QueryReasoningEngineRequestsPerMinutePerRegion,
            }
            if quota_id not in quotas:
                raise AgentRuntimeError(
                    f"No rate limiter is defined for quota {quota_id}, so the call to agent "
                    f"runtime in {project} was not made"
                )
            limiter = await quotas[quota_id]().limiter(project)
            _LIMITERS[key] = limiter
    return limiter


def _quota_for(endpoint: str) -> str:
    """The quota an endpoint counts against. A2A and the reasoning engine are granted separately."""
    return A2A_POST_QUOTA if endpoint == A2A_MESSAGE_SEND_ENDPOINT else QUERY_QUOTA


async def _count_call(name: str, quota_id: str) -> None:
    """Count this call for the runs that follow. It never waits: once the quota is full,
    `is_close_to_rate_limit` holds back runs that have not started."""
    project, region = name.split("/")[1], name.split("/")[3]
    await (await _limiter_for(quota_id, project, region)).record()


async def seconds_until_quota(name: str, quota_ids: tuple[str, ...]) -> float:
    """How long until every one of these quotas has room for this agent's project and region. One
    with no limiter yet has had no call counted against it."""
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
) -> tuple[str, float]:
    """Send a prompt through whichever endpoint serves the method the engine publishes, and answer
    with the body and the moment the turn's time runs out.

    Never marked `retryable`: a retried send invokes the agent a second time.

    `timeout` starts once the call has been counted, so it is only ever the agent's time. httpx
    bounds each read rather than the turn, so an agent that keeps emitting would outlast any value
    given there. The response is read in full before this returns, so a streaming endpoint has
    finished the turn by then.
    """
    await _count_call(name, _quota_for(endpoint))
    logger.debug(f"Sending a prompt to agent runtime {name!r} via {endpoint!r}")
    deadline = asyncio.get_running_loop().time() + timeout
    try:
        async with asyncio.timeout_at(deadline):
            response = await http_async_client.post(
                f"{_base_url(name)}{endpoint}",
                headers={"Authorization": f"Bearer {token}"},
                json=payload,
                timeout=httpx.Timeout(timeout, connect=DEFAULT_REQUEST_TIMEOUT),
            )
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as error:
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
    """Open a session under one user. The collection answers with an operation rather than the
    session, so this waits for it and reads the id out of what the operation carries."""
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
            f"Agent runtime '{name}' opened a session but named no id for it"
        )

    logger.info(f"Opened session {opened} on agent runtime {name}")
    return opened


async def read_conversation(
    name: str,
    session_id: str,
    wanted: int,
    token: str,
) -> tuple[list[ConversationTurn], bool]:
    """The last `wanted` turns of a session, oldest first, and whether that is all of them.

    The listing answers oldest-first, so asking for a cap of it would answer with the opening of a
    long conversation rather than what was just said.
    """
    events, complete = await read_session_events(
        name, session_id, wanted, "timestamp desc", token
    )

    turns = parse_answer(
        lambda: [ConversationTurn.from_event(event) for event in events],
        f"Agent runtime '{name}' answered the conversation in session {session_id}",
    )

    if not turns and not complete:
        # Nothing was read at all, so calling the conversation empty would be a false claim.
        raise AgentRuntimeError(
            f"The conversation in session {session_id} on agent runtime '{name}' could not be "
            "read: the listing offered another page but returned no turns."
        )

    # Read newest-first so a cap keeps the latest turns, then put them back in the order they
    # were said.
    turns.reverse()

    logger.info(
        f"Read {len(turns)} turns from session {session_id} on agent runtime {name}"
    )
    return turns, complete
