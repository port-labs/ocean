import json
from typing import Any, Self

import httpx
from port_ocean.exceptions.execution_manager import ActionExecutionError

# An upstream body reaches a Port run message untruncated. Set above a whole refusal from this
# API, which ends with the list of methods a caller can act on.
MAX_DETAIL_CHARS = 1000


def error_message(body: Any) -> str | None:
    """The message out of a Vertex AI error body, in either spelling this API uses.

    An engine's own failure answers with a single-element list rather than an object, and the
    message names the methods it publishes, so it is returned as it stands. A failure inside a
    successful response is flat instead, carrying `code` and `message` at the top level.
    """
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
    """What a failed request said, for the person who triggered the action."""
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
    """Raised when building or refreshing the integration's credentials failed outright, which a
    later attempt may survive where yielding no token at all would not."""

    DEFAULT_STATUS_LABEL = "Credentials unavailable"


class AgentNotTriggerableError(ActionExecutionError):
    """Raised when an engine publishes no method a message can be sent through."""

    DEFAULT_STATUS_LABEL = "Not triggerable"


class SessionNotSupportedError(ActionExecutionError):
    """Raised when a session input is supplied for an engine reached over A2A, which threads by
    task context rather than by session."""

    DEFAULT_STATUS_LABEL = "Session unsupported"


class SessionNotFoundError(ActionExecutionError):
    """Raised when a session belongs to a user other than the one named."""

    DEFAULT_STATUS_LABEL = "Session missing"


class AgentTaskFailedError(ActionExecutionError):
    """Raised when an agent answered with an error, or ended its task as failed."""

    DEFAULT_STATUS_LABEL = "Agent failed"


class AgentRuntimeError(ActionExecutionError):
    """Raised when Vertex AI refuses, or cannot be reached, on any call this package makes.

    Named for the API rather than for one action: the label reaches Port as it stands, and a
    failed read would otherwise be shown as a failed send.
    """

    DEFAULT_STATUS_LABEL = "Request failed"

    @classmethod
    def from_response(cls, response: httpx.Response, prefix: str) -> Self:
        return cls(f"{prefix}: {_response_detail(response)}")


class AgentGoneError(AgentRuntimeError):
    """Raised when the agent itself no longer exists, so nothing it was doing can finish."""


class TaskNotFoundError(AgentRuntimeError):
    """Raised when an agent does not know the task it was asked about.

    An agent that keeps its tasks in memory answers this for a live task most of the time, so one
    such answer does not say the task is gone.
    """
