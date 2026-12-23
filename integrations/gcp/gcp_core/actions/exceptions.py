import json
from typing import Any, Self

import httpx
from port_ocean.exceptions.execution_manager import ActionExecutionError

# An upstream body reaches a Port run message untruncated. Set above a whole refusal from this
# API, which ends with the list of methods a caller can act on.
MAX_DETAIL_CHARS = 1000


# A request that never left cannot have changed anything. Every other transport failure may have
# been applied, so a call that mutates must not report it as a definite failure.
NEVER_SENT = (
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.PoolTimeout,
    httpx.ProxyError,
    httpx.UnsupportedProtocol,
    httpx.LocalProtocolError,
)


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
    """Raised when no session answers for the user it was addressed with. A session read under any
    other user answers empty rather than refusing, so a wrong user and a wrong id look alike.
    """

    DEFAULT_STATUS_LABEL = "Session missing"


class AgentTaskFailedError(ActionExecutionError):
    """Raised when a task the agent was given reached a state other than completed."""

    DEFAULT_STATUS_LABEL = "Agent failed"


class SendAgentMessageIndeterminateError(ActionExecutionError):
    """Raised when the request reached the agent and its response did not come back, so whether
    the agent acted on the message is unknown."""

    DEFAULT_STATUS_LABEL = "Outcome unknown"


class CancelAgentTaskIndeterminateError(ActionExecutionError):
    """Raised when a cancel reached the agent and its answer did not come back, so whether the
    task was stopped is unknown."""

    DEFAULT_STATUS_LABEL = "Outcome unknown"


class CreateAgentSessionIndeterminateError(ActionExecutionError):
    """Raised when a create the API would have named reached the service and its answer did not
    come back, so a session may exist that nothing names."""

    DEFAULT_STATUS_LABEL = "Outcome unknown"


class DeleteAgentSessionIndeterminateError(ActionExecutionError):
    """Raised when a close reached the service and its answer did not come back, so whether the
    session is gone is unknown."""

    DEFAULT_STATUS_LABEL = "Outcome unknown"


class AgentRuntimeError(ActionExecutionError):
    """Raised when Vertex AI refuses, or cannot be reached, on any call this package makes.

    Named for the API rather than for one action: the label reaches Port as it stands, and a
    failed read would otherwise be shown as a failed send.
    """

    DEFAULT_STATUS_LABEL = "Request failed"

    @classmethod
    def from_response(cls, response: httpx.Response, prefix: str) -> Self:
        return cls(f"{prefix}: {_response_detail(response)}")


# `TimeoutError` is asyncio's bound on a whole call, which `httpx.HTTPError` does not cover.
TRANSPORT_FAILURES = (httpx.HTTPError, TimeoutError, json.JSONDecodeError)


def _failure_detail(error: Exception) -> str:
    """A parse failure names a line and a column of a body nobody will see."""
    if isinstance(error, json.JSONDecodeError):
        return "the answer was not JSON"
    return str(error)


def request_failed(
    error: Exception,
    doing: str,
    cut_off: type[ActionExecutionError] | None = None,
) -> ActionExecutionError:
    """`cut_off` is passed only where a retry costs something the API will not undo, and it carries
    the label Port shows. Without it the failure is reported as definite, which a read can always
    claim, and so can a call whose second attempt the API answers for itself. A request that never
    left is definite either way.
    """
    if isinstance(error, httpx.HTTPStatusError):
        if cut_off is not None and error.response.status_code >= 500:
            return cut_off(
                f"The request to {doing} was not seen through: "
                f"{_response_detail(error.response)}"
            )
        return AgentRuntimeError.from_response(error.response, f"Could not {doing}")
    detail = _failure_detail(error)
    if cut_off is None or isinstance(error, NEVER_SENT):
        return AgentRuntimeError(f"Could not {doing}: {detail}")
    return cut_off(f"The request to {doing} was not seen through: {detail}")
