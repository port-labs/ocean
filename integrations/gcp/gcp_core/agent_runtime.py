import json
import re
from typing import Any

from loguru import logger
from port_ocean.utils.async_http import http_async_client

REQUEST_TIMEOUT = 10.0

# The location segment is interpolated into the request host, so every segment is held to the
# characters GCP uses. A looser pattern lets a name carrying `?`, `#` or `@` end the host early and
# send the bearer token elsewhere, so the check lives here, beside the interpolation it protects.
RESOURCE_NAME_PATTERN = re.compile(
    r"^projects/[a-z0-9-]+/locations/[a-z0-9-]+/reasoningEngines/[a-z0-9-]+$"
)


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


async def send_message(
    name: str, endpoint: str, payload: dict[str, Any], token: str, timeout: float
) -> dict[str, Any] | None:
    """Sent without the `retryable` extension: the shared transport would otherwise retry this
    POST, and a retried send invokes the agent a second time.

    A2A answers with a task. The streaming endpoint's response type is `GoogleApiHttpBody`, so it
    is under no obligation to be JSON, and an empty or unparsable body reads as None rather than
    failing a send that arrived.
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
