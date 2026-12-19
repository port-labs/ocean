import json
import re
from typing import Any

from loguru import logger
from port_ocean.utils.async_http import http_async_client

REQUEST_TIMEOUT = 10.0
QUERY_ENDPOINT = ":query"
EVENTS_PAGE_SIZE = 100

# The location segment is interpolated into the request host, so every segment is held to the
# characters GCP uses. A looser pattern lets a name carrying `?`, `#` or `@` end the host early and
# send the bearer token elsewhere, so the check lives here, beside the interpolation it protects.
RESOURCE_NAME_PATTERN = re.compile(
    r"^projects/[a-z0-9-]+/locations/[a-z0-9-]+/reasoningEngines/[a-z0-9-]+$"
)

# A session id reaches the request path, so it is held to the same characters for the same reason.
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
    response = await http_async_client.get(
        _base_url(name),
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


async def read_task(name: str, task_id: str, token: str) -> dict[str, Any]:
    """Read an A2A task. Unlike the send, which wraps its task under `task`, this answers with the
    task itself."""
    response = await http_async_client.get(
        f"{_base_url(name)}/a2a/v1/tasks/{task_id}",
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


async def _query(
    name: str, class_method: str, method_input: dict[str, Any], token: str
) -> Any:
    """`:query` serves the methods an engine publishes that are not streamed, answering with
    whatever the method itself returned, under `output`."""
    response = await http_async_client.post(
        f"{_base_url(name)}{QUERY_ENDPOINT}",
        headers={"Authorization": f"Bearer {token}"},
        json={"classMethod": class_method, "input": method_input},
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return response.json().get("output")


async def create_session(
    name: str, class_method: str, user_id: str, token: str
) -> str | None:
    """Open a session, so a streaming turn has somewhere to be read back from. `class_method` is
    the engine's own name for it."""
    output = await _query(name, class_method, {"user_id": user_id}, token)
    session_id = (output or {}).get("id")
    return str(session_id) if session_id else None


async def read_session(
    name: str, class_method: str, session_id: str, user_id: str, token: str
) -> dict[str, Any]:
    """A session as its own user sees it. A session is addressed by user and session together, and
    one read under any other user answers empty rather than refusing, so this is also the only way
    to tell that the pair belongs together."""
    output = await _query(
        name, class_method, {"user_id": user_id, "session_id": session_id}, token
    )
    return output if isinstance(output, dict) else {}


async def delete_session(
    name: str, class_method: str, session_id: str, user_id: str, token: str
) -> None:
    """Drop a session opened for one message, which the engine would otherwise keep until its own
    expiry."""
    await _query(
        name, class_method, {"user_id": user_id, "session_id": session_id}, token
    )


async def read_session_events(
    name: str,
    session_id: str,
    token: str,
    after: str | None,
    page_size: int = EVENTS_PAGE_SIZE,
) -> list[dict[str, Any]]:
    """The newest events in a session, which is where a streaming turn is read back.

    Newest first, so a finished turn is seen without paging a long conversation, and bounded to
    what arrived after `after` so an existing conversation's history is not mistaken for the reply.
    """
    if not SESSION_ID_PATTERN.match(session_id):
        raise ValueError(f"{session_id!r} is not a session id")
    params: dict[str, Any] = {"orderBy": "timestamp desc", "pageSize": page_size}
    if after:
        params["filter"] = f'timestamp>"{after}"'
    response = await http_async_client.get(
        f"{_base_url(name)}/sessions/{session_id}/events",
        headers={"Authorization": f"Bearer {token}"},
        params=params,
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    # The collection is left out rather than returned empty while a session holds nothing.
    return list(response.json().get("sessionEvents", []))


async def send_message(
    name: str, endpoint: str, payload: dict[str, Any], token: str, timeout: float
) -> Any:
    """Never marked `retryable`: that extension is what would bring a POST into the shared
    transport's retry policy, and a retried send invokes the agent a second time.

    A2A answers with a task. The streaming endpoint's response type is `GoogleApiHttpBody`, so it
    is under no obligation to be JSON or to be an object, and an empty or unparsable body reads as
    None rather than failing a send that arrived. The caller decides what a body of any other shape
    means.
    """
    logger.debug(f"Sending a message to agent runtime {name!r} via {endpoint!r}")
    response = await http_async_client.post(
        f"{_base_url(name)}{endpoint}",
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
