import asyncio
import json
from typing import Any

import httpx
from loguru import logger
from pydantic import ValidationError
from port_ocean.helpers.retry import SKIP_RETRY_EXTENSION_KEY
from port_ocean.utils.async_http import http_async_client

from gcp_core.actions.exceptions import AgentRuntimeError, error_message
from gcp_core.actions.models import AgentSession, ConversationTurn
from gcp_core.helpers.ratelimiter.fixed_window import FixedWindowLimiter
from gcp_core.search.paginated_query import DEFAULT_REQUEST_TIMEOUT

# The send waits for an agent to work; every other call here waits for a page of data.
AGENT_TURN_TIMEOUT = 600.0

OPERATION_POLL_SECONDS = 1.0

# The endpoint's own default.
DEFAULT_EVENT_COUNT = 100

QUERY_ENDPOINT = ":query"
STREAM_QUERY_ENDPOINT = ":streamQuery"
A2A_MESSAGE_SEND_ENDPOINT = "/a2a/v1/message:send"

# How an engine says a method answers. Taken from live engines; the discovery document types
# classMethods as a free-form array and names none of these.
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


def _body(response: httpx.Response, doing: str) -> dict[str, Any]:
    """The object a call answered with.

    A 200 carrying anything but an object reaches `.get` as a list, a string or null and raises
    where nothing translates it, so the caller is told a call failed that in fact succeeded.

    The only place an HTTP failure becomes an `AgentRuntimeError`, so no caller above this one
    handles `httpx` and every refusal reaches Port with the upstream body in it.
    """
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        raise AgentRuntimeError.from_response(
            error.response, f"Could not {doing}"
        ) from error
    body = response.json()
    if not isinstance(body, dict):
        raise AgentRuntimeError(
            f"Agent runtime answered the request to {doing} with {type(body).__name__} rather "
            f"than an object, so there is nothing to read"
        )
    return body


async def _get(
    url: str, token: str, doing: str, params: dict[str, Any] | None = None
) -> dict[str, Any]:
    """One read. Every reader here sends the same header and the same bound."""
    response = await http_async_client.get(
        url,
        headers={"Authorization": f"Bearer {token}"},
        params=params,
        timeout=DEFAULT_REQUEST_TIMEOUT,
    )
    return _body(response, doing)


async def read_engine(name: str, token: str) -> dict[str, Any]:
    """Read on every call: a redeployment changes the methods an engine publishes."""
    return await _get(_base_url(name), token, f"read agent runtime '{name}'")


async def read_task(name: str, task_id: str, token: str) -> dict[str, Any]:
    """Read an A2A task. The send wraps its task under `task`; this answers with the task itself."""
    url = f"{_base_url(name)}/a2a/v1/tasks/{task_id}"
    return await _get(url, token, f"read task {task_id} on agent runtime '{name}'")


async def cancel_task(name: str, task_id: str, token: str) -> dict[str, Any]:
    """Cancel an A2A task. Answers with the task, as the read does.

    Never marked `retryable`: the agent refuses a second cancel with a 409 naming the state it
    reached, so a retry would turn a cancel that worked into a reported failure.
    """
    url = f"{_base_url(name)}/a2a/v1/tasks/{task_id}:cancel"
    await _wait_for_quota(name, A2A_POST_QUOTA)
    response = await http_async_client.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json={},
        timeout=DEFAULT_REQUEST_TIMEOUT,
    )
    return _body(response, f"cancel task {task_id} on agent runtime '{name}'")


async def read_session(name: str, session_id: str, token: str) -> dict[str, Any]:
    """One session, addressed directly. Answers with `userId`, so the caller can prove the pair
    rather than infer it from an empty read."""
    url = _api_url(name, f"{name}/sessions/{session_id}")
    return await _get(
        url, token, f"read session {session_id} on agent runtime '{name}'"
    )


async def create_session(
    name: str,
    session_id: str | None,
    body: dict[str, Any],
    token: str,
) -> dict[str, Any] | None:
    """Open a session with everything it carries, in one call.

    The engine's own `create_session` takes only the user, the id and the state, so anything else
    would need a second call once the session already existed, and a refusal there would leave it
    behind. Here the API refuses the whole thing and creates nothing.

    Answers with an operation rather than the session, so this waits for it and returns what the
    operation carries.
    """
    url = f"{_base_url(name)}/sessions"
    response = await http_async_client.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        params={"sessionId": session_id} if session_id else None,
        json=body,
        timeout=DEFAULT_REQUEST_TIMEOUT,
    )
    return await _await_operation(
        name, response, token, f"open a session on agent runtime '{name}'"
    )


async def _await_operation(
    name: str, response: httpx.Response, token: str, doing: str
) -> dict[str, Any] | None:
    """Wait for a long-running operation and return what it produced.

    Nothing else in this integration waits on one. Bounded by the same deadline as the calls it
    polls, so a service that never finishes does not hold an action worker.
    """
    operation = _body(response, doing)
    operation_name = operation.get("name")
    if not operation_name:
        raise AgentRuntimeError(
            f"The call to {doing} was accepted, but answered with no operation to wait on, "
            f"so whether it took effect is unknown"
        )

    # The operation names itself by project number where the engine was named by project id.
    url = _api_url(name, str(operation_name))
    async with asyncio.timeout(DEFAULT_REQUEST_TIMEOUT):
        while not operation.get("done"):
            await asyncio.sleep(OPERATION_POLL_SECONDS)
            response = await http_async_client.get(
                url,
                headers={"Authorization": f"Bearer {token}"},
                timeout=DEFAULT_REQUEST_TIMEOUT,
            )
            operation = _body(response, doing)

    reported = error_message(operation)
    if reported:
        raise AgentRuntimeError(f"Could not {doing}: {reported}")
    result = operation.get("response")
    return dict(result) if isinstance(result, dict) else None


async def delete_session(name: str, session_id: str, token: str) -> None:
    """Close a session. The collection answers with an operation, as the create does."""
    url = _api_url(name, f"{name}/sessions/{session_id}")
    response = await http_async_client.delete(
        url,
        headers={"Authorization": f"Bearer {token}"},
        timeout=DEFAULT_REQUEST_TIMEOUT,
        extensions={SKIP_RETRY_EXTENSION_KEY: True},
    )
    await _await_operation(
        name, response, token, f"close session {session_id} on agent runtime '{name}'"
    )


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
    headers = {"Authorization": f"Bearer {token}"}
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

            response = await http_async_client.get(
                url, headers=headers, params=params, timeout=DEFAULT_REQUEST_TIMEOUT
            )
            body = _body(
                response, f"read session {session_id} on agent runtime '{name}'"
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

QUOTA_WAIT_MARGIN = 1.0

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


async def _wait_for_quota(name: str, quota_id: str) -> None:
    """Count this call against the project's own minute before making it.

    The retrying transport does not resend a POST, so a 429 on a send or a cancel reaches whoever
    triggered the action as a failure. Waiting is bounded by one window: past that the window is
    not the thing standing in the way.
    """
    project, region = name.split("/")[1], name.split("/")[3]
    limiter = await _limiter_for(quota_id, project, region)
    try:
        # A margin over the window: `acquire` tests its timeout before it tests whether the
        # window reset, so a wait of exactly one window loses the slot it waited for.
        await limiter.acquire(timeout=limiter.time_period + QUOTA_WAIT_MARGIN)
    except TimeoutError as error:
        raise AgentRuntimeError(
            f"The integration's own share of {quota_id} for {project} in {region} stayed "
            f"full for a whole window, so the call to agent runtime '{name}' was not made"
        ) from error


async def send_message(
    name: str,
    endpoint: str,
    payload: dict[str, Any],
    token: str,
    timeout: float,
    via: str,
) -> Any:
    """Send a message through whichever endpoint serves the method the engine publishes.

    Never marked `retryable`: a retried send invokes the agent a second time.

    The response is read in full before this returns, so a streaming endpoint has finished the
    turn by then. `:streamQuery` answers with `GoogleApiHttpBody`, which need not be JSON or an
    object, so a body that does not parse is answered as the text it was. Only a body with no
    bytes at all reads as None, which is how a turn the agent failed arrives.

    httpx bounds each read, not the turn, so an agent that keeps emitting outlasts any value given
    here. `timeout` is the whole turn; connect keeps the bound every other call here uses, so a
    `TimeoutError` can only mean the request was written and the response did not finish.
    """
    url = f"{_base_url(name)}{endpoint}"
    await _wait_for_quota(name, _quota_for(endpoint))
    logger.debug(f"Sending a message to agent runtime {name!r} via {endpoint!r}")
    async with asyncio.timeout(timeout):
        response = await http_async_client.post(
            url,
            headers={"Authorization": f"Bearer {token}"},
            json=payload,
            timeout=httpx.Timeout(timeout, connect=DEFAULT_REQUEST_TIMEOUT),
        )
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        raise AgentRuntimeError.from_response(
            error.response,
            f"Could not send a message to agent runtime '{name}' via {via}",
        ) from error
    if not response.content:
        return None
    try:
        return response.json()
    except json.JSONDecodeError:
        logger.debug(
            f"Agent runtime {name!r} answered {endpoint!r} with a body that is not JSON"
        )
        return response.text


async def open_session(
    name: str,
    session_id: str | None,
    body: dict[str, Any],
    token: str,
) -> str:
    session = await create_session(name, session_id, body, token)
    if session is None:
        raise AgentRuntimeError(
            f"Agent runtime '{name}' finished opening a session without describing it"
        )

    try:
        opened = AgentSession.model_validate(session).session_id
    except ValidationError as error:
        raise AgentRuntimeError(
            f"Agent runtime '{name}' opened a session and described it in a shape this action "
            f"cannot read: {error}"
        ) from error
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

    try:
        turns = [ConversationTurn.from_event(event) for event in events]
    except ValidationError as error:
        raise AgentRuntimeError(
            f"Agent runtime '{name}' answered session {session_id} with a turn this action "
            f"cannot read: {error}"
        ) from error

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
