from typing import Any

from loguru import logger
from port_ocean.utils.async_http import http_async_client

REQUEST_TIMEOUT = 10.0


def _base_url(name: str) -> str:
    """`name` is the engine's own resource name, which carries the region the host is keyed on."""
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

    A2A answers with a task; the streaming endpoint answers `200` with an empty body, which is
    returned as None rather than parsed.
    """
    logger.debug(f"Sending a message to agent runtime {name!r} via {endpoint!r}")
    response = await http_async_client.post(
        f"{_base_url(name)}{endpoint}",
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
        timeout=timeout,
    )
    response.raise_for_status()
    return response.json() if response.content else None
