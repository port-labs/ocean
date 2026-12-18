import json
from typing import Any, Self

import httpx
from port_ocean.exceptions.execution_manager import ActionExecutionError

# An upstream body is third-party text and the client facade truncates nothing on the way to Port.
MAX_DETAIL_CHARS = 500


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
        return str(message) if message else "an unspecified error"

    if body.get("code") is not None and body.get("message") is not None:
        return str(body["message"])
    return None


def _response_detail(response: httpx.Response) -> str:
    """What a failed request said, for the person who triggered the action."""
    try:
        message = error_message(response.json())
    except json.JSONDecodeError:
        message = None

    if message:
        return message
    text = response.text.strip()[:MAX_DETAIL_CHARS]
    return text or f"HTTP {response.status_code}"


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
    """Raised when a session is supplied for an engine reached over A2A, which threads by task
    context rather than by session."""

    DEFAULT_STATUS_LABEL = "Session unsupported"


class SessionNotFoundError(ActionExecutionError):
    """Raised when no session answers for the user it was addressed with. A session read under any
    other user answers empty rather than refusing, so a wrong user and a wrong id look alike.
    """

    DEFAULT_STATUS_LABEL = "No such session"


class WaitNotSupportedError(ActionExecutionError):
    """Raised when completion is asked for on a transport that reports no state to wait on."""

    DEFAULT_STATUS_LABEL = "Wait unsupported"


class AgentTaskFailedError(ActionExecutionError):
    """Raised when a task the agent was given reached a state other than completed."""

    DEFAULT_STATUS_LABEL = "Agent failed"


class AgentTaskTimedOutError(ActionExecutionError):
    """Raised when a task is still unsettled once the poll budget is spent."""

    DEFAULT_STATUS_LABEL = "Timed out"


class SendAgentMessageIndeterminateError(ActionExecutionError):
    """Raised when a send is cut off before the API answered, so whether it arrived is unknown."""

    DEFAULT_STATUS_LABEL = "Outcome unknown"


class SendAgentMessageError(ActionExecutionError):
    """Raised when Vertex AI returns an error while reading or messaging an engine."""

    DEFAULT_STATUS_LABEL = "Send failed"

    @classmethod
    def from_response(cls, response: httpx.Response, prefix: str) -> Self:
        return cls(f"{prefix}: {_response_detail(response)}")
