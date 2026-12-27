import json
from typing import Any, Self

import httpx
from port_ocean.exceptions.execution_manager import ActionExecutionError

MAX_DETAIL_CHARS = 1000


def error_message(body: Any) -> str | None:
    """Read the message out of any of the error bodies Vertex AI answers with."""
    if isinstance(body, list) and body:
        body = body[0]
    if not isinstance(body, dict):
        return None

    error = body.get("error")
    if isinstance(error, dict):
        message = error.get("message")
        return str(message)[:MAX_DETAIL_CHARS] if message else "an unspecified error"

    if body.get("code") is not None and body.get("message") is not None:
        return str(body["message"])[:MAX_DETAIL_CHARS]
    return None


def _response_detail(response: httpx.Response) -> str:
    """Describe a failed request for the person who triggered the action."""
    try:
        message = error_message(response.json())
    except json.JSONDecodeError:
        message = None

    if message:
        return message[:MAX_DETAIL_CHARS]
    text = response.text.strip()
    return text[:MAX_DETAIL_CHARS] or f"HTTP {response.status_code}"


class MissingAccessTokenError(ActionExecutionError):
    """Raised when the integration's credentials yield no access token."""

    DEFAULT_STATUS_LABEL = "No credentials"


class AccessTokenError(ActionExecutionError):
    """Raised when the integration's credentials could not be built or refreshed."""

    DEFAULT_STATUS_LABEL = "Credentials unavailable"


class AgentNotTriggerableError(ActionExecutionError):
    """Raised when an agent publishes no method a prompt can be sent through."""

    DEFAULT_STATUS_LABEL = "Not triggerable"


class SessionNotSupportedError(ActionExecutionError):
    """Raised when a session or context input does not apply to the agent."""

    DEFAULT_STATUS_LABEL = "Session unsupported"


class SessionNotFoundError(ActionExecutionError):
    """Raised when a session belongs to a user other than the one named."""

    DEFAULT_STATUS_LABEL = "Session missing"


class AgentTaskFailedError(ActionExecutionError):
    """Raised when an agent answered with an error, or ended its task as failed."""

    DEFAULT_STATUS_LABEL = "Agent failed"


class AgentRuntimeError(ActionExecutionError):
    """Raised when Vertex AI refuses a call or cannot be reached."""

    DEFAULT_STATUS_LABEL = "Request failed"

    @classmethod
    def from_response(cls, response: httpx.Response, prefix: str) -> Self:
        return cls(f"{prefix}: {_response_detail(response)}")


class AgentGoneError(AgentRuntimeError):
    """Raised when the agent itself no longer exists."""


class TaskNotFoundError(AgentRuntimeError):
    """Raised when the copy of the agent that answered does not hold the task."""
