import json
import re
from typing import Any

from loguru import logger
from port_ocean.utils.async_http import http_async_client

from gcp_core.actions.exceptions import AgentRuntimeError, error_message

# Every call here but the send reads a page of data, and is bounded like the integration's others.
from gcp_core.search.paginated_query import DEFAULT_REQUEST_TIMEOUT

# A send waits for the agent to work, where every other call here waits for a page of data. Chosen
# rather than derived: the API publishes no bound of its own for this endpoint.
AGENT_TURN_TIMEOUT = 600.0

# The events listing's own default, quoted from the parameter: "If unspecified, at most 100 events
# will be returned." Taken as the count this reads to when a caller names none, so an unbounded
# conversation cannot be asked for by leaving the input out.
DEFAULT_EVENT_COUNT = 100

# `classMethod` is optional on the first two, and each defaults to the method of the same name.
QUERY_ENDPOINT = ":query"
STREAM_QUERY_ENDPOINT = ":streamQuery"
A2A_MESSAGE_SEND_ENDPOINT = "/a2a/v1/message:send"

# The location segment is interpolated into the request host, so every segment is held to the
# characters GCP uses. A looser pattern lets a name carrying `?`, `#` or `@` end the host early and
# send the bearer token elsewhere, so the check lives here, beside the interpolation it protects.
RESOURCE_NAME_PATTERN = re.compile(
    r"^projects/[a-z0-9-]+/locations/[a-z0-9-]+/reasoningEngines/[a-z0-9-]+$"
)


# A task id reaches the request path, so it is held to the characters an id uses, for the same
# reason the resource name is.
TASK_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")

# A session id reaches the request path when its metadata is set, so it is held to the same
# characters for the same reason.
SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


def _base_url(name: str) -> str:
    """`name` is the engine's own resource name, which carries the region the host is keyed on."""
    if not RESOURCE_NAME_PATTERN.match(name):
        raise ValueError(f"{name!r} is not an Agent Runtime resource name")
    location = name.split("/")[3]
    return f"https://{location}-aiplatform.googleapis.com/v1beta1/{name}"


async def read_engine(name: str, token: str) -> dict[str, Any]:
    """Read on every call: the methods an engine publishes decide which endpoint serves it, and a
    redeployment can change them between resyncs."""
    url = _base_url(name)
    response = await http_async_client.get(
        url,
        headers={"Authorization": f"Bearer {token}"},
        timeout=DEFAULT_REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return dict(response.json())


async def read_task(
    name: str, task_id: str, token: str, history_length: int | None
) -> dict[str, Any]:
    """Read an A2A task. Unlike the send, which wraps its task under `task`, this answers with the
    task itself.

    `history_length` is the API's own parameter for how many turns come back; unset returns the
    whole conversation, which its description says outright.
    """
    if not TASK_ID_PATTERN.match(task_id):
        raise ValueError(f"{task_id!r} is not an A2A task id")
    url = f"{_base_url(name)}/a2a/v1/tasks/{task_id}"
    params = {"historyLength": history_length} if history_length is not None else None
    response = await http_async_client.get(
        url,
        headers={"Authorization": f"Bearer {token}"},
        params=params,
        timeout=DEFAULT_REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return dict(response.json())


async def _query(
    name: str, class_method: str, method_input: dict[str, Any], token: str
) -> dict[str, Any]:
    """`:query` serves the methods an engine publishes that are not streamed, answering with
    whatever the method itself returned, under `output`.

    Session management goes through here rather than through the REST collection, which answers
    with a long-running operation: a workflow that creates a session and sends into it at once
    would otherwise race the creation.
    """
    url = f"{_base_url(name)}{QUERY_ENDPOINT}"
    response = await http_async_client.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json={"classMethod": class_method, "input": method_input},
        timeout=DEFAULT_REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    body = response.json()
    # A 2xx means the call was served, not that the method succeeded.
    reported = error_message(body)
    if reported:
        raise AgentRuntimeError(
            f"Agent runtime '{name}' answered '{class_method}' with an error: {reported}"
        )
    output = body.get("output") if isinstance(body, dict) else None
    return output if isinstance(output, dict) else {}


async def read_session(
    name: str, class_method: str, session_id: str, user_id: str, token: str
) -> dict[str, Any]:
    """A session as its own user sees it. A session is addressed by user and session together, and
    one read under any other user answers empty rather than refusing, so this is also the only way
    to tell that the pair belongs together."""
    return await _query(
        name, class_method, {"user_id": user_id, "session_id": session_id}, token
    )


async def create_session(
    name: str,
    class_method: str,
    user_id: str,
    session_id: str | None,
    state: dict[str, Any] | None,
    token: str,
) -> dict[str, Any]:
    """Open a session, answering with the session itself rather than with an operation to wait on.

    `session_id` names it, so a workflow can address a session it has not created yet. `state` is
    the session's own memory, which survives every later change to its metadata.
    """
    method_input: dict[str, Any] = {"user_id": user_id}
    if session_id is not None:
        method_input["session_id"] = session_id
    if state is not None:
        method_input["state"] = state
    return await _query(name, class_method, method_input, token)


async def delete_session(
    name: str, class_method: str, session_id: str, user_id: str, token: str
) -> None:
    """Drop a session. Through the class method, which answers once it is done, rather than the
    REST collection, which answers with an operation."""
    await _query(
        name, class_method, {"user_id": user_id, "session_id": session_id}, token
    )


async def patch_session(
    name: str, session_id: str, fields: dict[str, Any], token: str
) -> dict[str, Any]:
    """Set a session's own metadata, in one call that answers with the session.

    Every field being written travels in the mask together: a patch that leaves `labels` out of
    the mask empties them, so this is called once, on a session just created, and never again.
    """
    if not SESSION_ID_PATTERN.match(session_id):
        raise ValueError(f"{session_id!r} is not a session id")
    url = f"{_base_url(name)}/sessions/{session_id}"
    response = await http_async_client.patch(
        url,
        headers={"Authorization": f"Bearer {token}"},
        params={"updateMask": ",".join(sorted(fields))},
        json=fields,
        timeout=DEFAULT_REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return dict(response.json())


async def read_session_events(
    name: str,
    session_id: str,
    wanted: int,
    order_by: str | None,
    listing_filter: str | None,
    token: str,
) -> list[dict[str, Any]]:
    """The turns of one conversation, read up to `wanted` of them or to the end of the listing.

    `get_session` carries the same events, but in one unpaged, unordered, unfiltered response, so a
    long conversation would arrive whole or not at all. This endpoint is the one that bounds it,
    and the only one that can be asked for the newest turns or for a window of them.

    A page may come back shorter than it was asked for, which the parameter says outright, so what
    ends this is the absence of `nextPageToken` -- documented as there being no further pages --
    rather than a short page.
    """
    if not SESSION_ID_PATTERN.match(session_id):
        raise ValueError(f"{session_id!r} is not a session id")
    url = f"{_base_url(name)}/sessions/{session_id}/events"
    headers = {"Authorization": f"Bearer {token}"}
    events: list[dict[str, Any]] = []
    page_token: str | None = None
    page = 0

    while True:
        # Only the shortfall is asked for, so the last page cannot overshoot what was wanted.
        params: dict[str, Any] = {"pageSize": wanted - len(events)}
        if order_by:
            params["orderBy"] = order_by
        if listing_filter:
            params["filter"] = listing_filter
        if page_token:
            params["pageToken"] = page_token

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
            # The count is the only thing that would otherwise end this, so a page that offers
            # another token while adding nothing would hold an action worker for good.
            logger.warning(
                f"The events listing for session {session_id} offered another page after an "
                f"empty one, so it was stopped at {len(events)} events"
            )
            return events

        if not page_token or len(events) >= wanted:
            logger.debug(
                f"Read {len(events)} events from session {session_id} over {page} page(s)"
            )
            return events[:wanted]


async def send_message(
    name: str, endpoint: str, payload: dict[str, Any], token: str, timeout: float
) -> Any:
    """Send a message through whichever endpoint serves the method the engine publishes.

    Never marked `retryable`: that extension is what would bring a POST into the shared transport's
    retry policy, and a retried send invokes the agent a second time.

    The response is read in full before this returns, so a streaming endpoint has finished the turn
    by then. `:streamQuery` answers with `GoogleApiHttpBody`, which is under no obligation to be
    JSON or to be an object, so an empty or unreadable body reads as None and the caller decides
    what that means.
    """
    url = f"{_base_url(name)}{endpoint}"
    logger.debug(f"Sending a message to agent runtime {name!r} via {endpoint!r}")
    response = await http_async_client.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
        timeout=timeout,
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
