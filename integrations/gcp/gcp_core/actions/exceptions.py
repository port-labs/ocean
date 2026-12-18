import json
from typing import Self

import httpx
from port_ocean.exceptions.execution_manager import ActionExecutionError


def _response_detail(response: httpx.Response) -> str:
    """Pull the most useful message out of a Vertex AI error response.

    An engine's own failure answers with a single-element list rather than an object, and names the
    methods it publishes inside the message, so the message is returned as it stands.
    """
    try:
        body = response.json()
    except json.JSONDecodeError:
        body = None

    if isinstance(body, list) and body:
        body = body[0]

    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict) and isinstance(error.get("message"), str):
            return error["message"]

    text = response.text.strip()
    return text or f"HTTP {response.status_code}"


class MissingAccessTokenError(ActionExecutionError):
    """Raised when the integration's credentials yield no access token."""

    DEFAULT_STATUS_LABEL = "No credentials"


class AgentNotTriggerableError(ActionExecutionError):
    """Raised when an engine publishes no method a message can be sent through."""

    DEFAULT_STATUS_LABEL = "Not triggerable"


class SessionNotSupportedError(ActionExecutionError):
    """Raised when a session is supplied for an engine reached over A2A, which threads by task
    context rather than by session."""

    DEFAULT_STATUS_LABEL = "Session unsupported"


class WaitNotSupportedError(ActionExecutionError):
    """Raised when completion is asked for on a transport that reports no state to wait on."""

    DEFAULT_STATUS_LABEL = "Wait unsupported"


class AgentTaskFailedError(ActionExecutionError):
    """Raised when a task the agent was given reached a state other than completed."""

    DEFAULT_STATUS_LABEL = "Agent failed"


class AgentTaskTimedOutError(ActionExecutionError):
    """Raised when a task is still unsettled once the poll budget is spent."""

    DEFAULT_STATUS_LABEL = "Timed out"


class SendAgentMessageError(ActionExecutionError):
    """Raised when Vertex AI returns an error while reading or messaging an engine."""

    DEFAULT_STATUS_LABEL = "Send failed"

    @classmethod
    def from_response(cls, response: httpx.Response, prefix: str) -> Self:
        return cls(f"{prefix}: {_response_detail(response)}")
