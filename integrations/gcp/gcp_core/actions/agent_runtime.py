import asyncio
import json
import re
from typing import TYPE_CHECKING, Any

import httpx
from loguru import logger
from port_ocean.utils.async_http import http_async_client

from gcp_core.actions.exceptions import AgentRuntimeError, error_message
from gcp_core.search.paginated_query import DEFAULT_REQUEST_TIMEOUT

if TYPE_CHECKING:
    from gcp_core.helpers.ratelimiter.base import GCPResourceRateLimiter
    from gcp_core.helpers.ratelimiter.fixed_window import FixedWindowLimiter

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

A2A_API_MODE = "a2a_extension"
UNARY_API_MODE = ""
STREAMING_API_MODES = frozenset({"stream", "async_stream"})
KNOWN_API_MODES = frozenset({UNARY_API_MODE, A2A_API_MODE}) | STREAMING_API_MODES

# The location segment is interpolated into the request host, and the ids into the request path.
RESOURCE_NAME_PATTERN = re.compile(
    r"^projects/[a-z0-9-]+/locations/[a-z0-9-]+/reasoningEngines/[a-z0-9-]+$"
)
TASK_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")
SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")
# What `sessions.create` documents for an id it has not issued, which is narrower than the above.
NEW_SESSION_ID_PATTERN = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")


def _api_url(name: str, path: str) -> str:
    """The engine's resource name carries the region the host is keyed on; `path` is what to
    address on it, which is not always the engine itself."""
    if not RESOURCE_NAME_PATTERN.match(name):
        raise ValueError(f"{name!r} is not an Agent Runtime resource name")
    location = name.split("/")[3]
    host = (
        AIPLATFORM_HOST
        if location == GLOBAL_LOCATION
        else f"{location}-{AIPLATFORM_HOST}"
    )
    return f"https://{host}/v1beta1/{path}"


def _base_url(name: str) -> str:
    return _api_url(name, name)


_LIMITERS: dict[tuple[str, str], "FixedWindowLimiter"] = {}


async def _quota(name: str, quota_id: str) -> "FixedWindowLimiter":
    """The per-minute allowance for this call, so a burst waits for the next window instead of
    being refused. Keyed by project and region, which is how GCP publishes every one of them.

    Built from the quota's published default rather than read from the Cloud Quotas API: reading
    it is cached in the scope of a resync event, and an action run has none, so the read would
    raise. The published default is also what the read would return for an untouched project, and
    it costs no call and no extra permission. A project whose quota was raised is held to the
    default until the read is reachable from here.

    `ratelimiter.base` reads the integration config as it is imported, and an action module is
    imported before Ocean is initialised, so the import waits until there is a call to bound.
    """
    from gcp_core.helpers.ratelimiter import overrides

    parts = name.split("/")
    key = (f"{parts[1]}/{parts[3]}", quota_id)
    if key not in _LIMITERS:
        quota: GCPResourceRateLimiter = getattr(overrides, quota_id)()
        _LIMITERS[key] = await quota.default_rate_limiter()
    return _LIMITERS[key]


async def read_engine(name: str, token: str) -> dict[str, Any]:
    """Read on every call: a redeployment changes the methods an engine publishes."""
    url = _base_url(name)
    response = await http_async_client.get(
        url,
        headers={"Authorization": f"Bearer {token}"},
        timeout=DEFAULT_REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return dict(response.json())


async def read_task(name: str, task_id: str, token: str) -> dict[str, Any]:
    """Read an A2A task. The send wraps its task under `task`; this answers with the task itself."""
    if not TASK_ID_PATTERN.match(task_id):
        raise ValueError(f"{task_id!r} is not an A2A task id")
    url = f"{_base_url(name)}/a2a/v1/tasks/{task_id}"
    async with await _quota(name, "A2AAgentGetRequestsPerMinutePerProject"):
        response = await http_async_client.get(
            url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=DEFAULT_REQUEST_TIMEOUT,
        )
    response.raise_for_status()
    return dict(response.json())


async def read_session(name: str, session_id: str, token: str) -> dict[str, Any]:
    """One session, addressed directly. Answers with `userId`, so the caller can prove the pair
    rather than infer it from an empty read."""
    url = _api_url(name, f"{name}/sessions/{session_id}")
    response = await http_async_client.get(
        url,
        headers={"Authorization": f"Bearer {token}"},
        timeout=DEFAULT_REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return dict(response.json())


async def create_session(
    name: str,
    session_id: str | None,
    body: dict[str, Any],
    token: str,
) -> dict[str, Any]:
    """Open a session with everything it carries, in one call.

    The engine's own `create_session` takes only the user, the id and the state, so anything else
    would need a second call once the session already existed, and a refusal there would leave it
    behind. Here the API refuses the whole thing and creates nothing.

    Answers with an operation rather than the session, so this waits for it and returns what the
    operation carries.
    """
    if session_id is not None and not SESSION_ID_PATTERN.match(session_id):
        raise ValueError(f"{session_id!r} is not a session id")
    url = f"{_base_url(name)}/sessions"
    async with await _quota(name, "SessionWriteRequestsPerMinutePerProject"):
        response = await http_async_client.post(
            url,
            headers={"Authorization": f"Bearer {token}"},
            params={"sessionId": session_id} if session_id else None,
            json=body,
            timeout=DEFAULT_REQUEST_TIMEOUT,
        )
    response.raise_for_status()
    return await _await_operation(
        name, dict(response.json()), token, "open the session"
    )


async def _await_operation(
    name: str, operation: dict[str, Any], token: str, doing: str
) -> dict[str, Any]:
    """Wait for a long-running operation and return what it produced.

    Nothing else in this integration waits on one. Bounded by the same deadline as the calls it
    polls, so a service that never finishes does not hold an action worker.
    """
    operation_name = operation.get("name")
    if not operation_name:
        raise AgentRuntimeError(
            f"Agent runtime '{name}' answered the call to {doing} with no operation to "
            f"wait on"
        )

    # The operation names itself by project number where the engine was named by project id.
    url = _api_url(name, str(operation_name))
    try:
        async with asyncio.timeout(DEFAULT_REQUEST_TIMEOUT):
            while not operation.get("done"):
                await asyncio.sleep(OPERATION_POLL_SECONDS)
                response = await http_async_client.get(
                    url,
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=DEFAULT_REQUEST_TIMEOUT,
                )
                response.raise_for_status()
                operation = dict(response.json())
    except httpx.HTTPStatusError as error:
        raise AgentRuntimeError.from_response(
            error.response,
            f"Agent runtime '{name}' accepted the request but whether it finished is unknown",
        ) from error
    except (httpx.HTTPError, TimeoutError, json.JSONDecodeError) as error:
        raise AgentRuntimeError(
            f"Agent runtime '{name}' accepted the request but whether it finished is unknown: "
            f"{error}"
        ) from error

    reported = error_message(operation)
    if reported:
        raise AgentRuntimeError(f"Agent runtime '{name}' could not {doing}: {reported}")
    result = operation.get("response")
    return dict(result) if isinstance(result, dict) else {}


async def delete_session(name: str, session_id: str, token: str) -> None:
    """Close a session. The collection answers with an operation, as the create does."""
    url = _api_url(name, f"{name}/sessions/{session_id}")
    async with await _quota(name, "SessionWriteRequestsPerMinutePerProject"):
        response = await http_async_client.delete(
            url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=DEFAULT_REQUEST_TIMEOUT,
        )
    response.raise_for_status()
    await _await_operation(name, dict(response.json()), token, "close the session")


async def read_session_events(
    name: str,
    session_id: str,
    wanted: int,
    order_by: str | None,
    listing_filter: str | None,
    token: str,
) -> tuple[list[dict[str, Any]], bool]:
    """The turns of one conversation, up to `wanted` of them or to the end of the listing.

    `get_session` carries the same events unpaged, unordered and unfiltered. A page may be shorter
    than it was asked for, so the absence of `nextPageToken` ends this rather than a short page.

    Answers with the turns and whether the listing was read to its end, because a listing that
    stops early is not the same as a conversation that is short.
    """
    if not SESSION_ID_PATTERN.match(session_id):
        raise ValueError(f"{session_id!r} is not a session id")
    url = f"{_base_url(name)}/sessions/{session_id}/events"
    headers = {"Authorization": f"Bearer {token}"}
    events: list[dict[str, Any]] = []
    page_token: str | None = None
    page = 0
    reads = await _quota(name, "SessionReadRequestsPerMinutePerProject")

    async with asyncio.timeout(DEFAULT_REQUEST_TIMEOUT):
        while True:
            # Only the shortfall, so the last page cannot overshoot.
            params: dict[str, Any] = {"pageSize": wanted - len(events)}
            if order_by:
                params["orderBy"] = order_by
            if listing_filter:
                params["filter"] = listing_filter
            if page_token:
                params["pageToken"] = page_token

            async with reads:
                response = await http_async_client.get(
                    url, headers=headers, params=params, timeout=DEFAULT_REQUEST_TIMEOUT
                )
            response.raise_for_status()
            body = response.json()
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


async def send_message(
    name: str, endpoint: str, payload: dict[str, Any], token: str, timeout: float
) -> Any:
    """Send a message through whichever endpoint serves the method the engine publishes.

    Never marked `retryable`: a retried send invokes the agent a second time.

    The response is read in full before this returns, so a streaming endpoint has finished the
    turn by then. `:streamQuery` answers with `GoogleApiHttpBody`, which need not be JSON or an
    object, so an unreadable body reads as None and the caller decides what that means.

    httpx bounds each read, not the turn, so an agent that keeps emitting outlasts any value given
    here. `timeout` is the whole turn; connect keeps the bound every other call here uses, so a
    `TimeoutError` can only mean the request was written and the response did not finish.
    """
    url = f"{_base_url(name)}{endpoint}"
    logger.debug(f"Sending a message to agent runtime {name!r} via {endpoint!r}")
    spends = (
        "A2AAgentPostRequestsPerMinutePerProject"
        if endpoint == A2A_MESSAGE_SEND_ENDPOINT
        else "QueryReasoningEngineRequestsPerMinutePerProject"
    )
    async with await _quota(name, spends), asyncio.timeout(timeout):
        response = await http_async_client.post(
            url,
            headers={"Authorization": f"Bearer {token}"},
            json=payload,
            timeout=httpx.Timeout(timeout, connect=DEFAULT_REQUEST_TIMEOUT),
        )
    response.raise_for_status()
    if not response.content:
        return None
    try:
        return response.json()
    except json.JSONDecodeError:
        logger.debug(
            f"Agent runtime {name!r} answered {endpoint!r} with a body that is not JSON"
        )
        return None
