import json
from typing import Any

import httpx
from port_ocean.exceptions.execution_manager import ActionExecutionError
from pydantic import BaseModel, ValidationError

PERMISSIONS_DOCS_URL = "https://docs.litellm.ai/docs/proxy/virtual_keys"


class LitellmConfigError(Exception):
    """The proxy URL or token cannot be used."""


class LitellmResponseError(Exception):
    """The proxy answered with a body the client cannot read."""


class InvalidTokenError(Exception):
    def __init__(self, endpoint: str) -> None:
        super().__init__(
            f"LiteLLM rejected litellmAccessToken on {endpoint}. Check that it is the "
            "proxy master key or an active virtual key for this proxy. "
            f"See {PERMISSIONS_DOCS_URL}."
        )


class MissingScopeError(Exception):
    def __init__(self, endpoint: str) -> None:
        super().__init__(
            f"Permission denied for {endpoint}. The LiteLLM key needs proxy admin "
            "access, or a virtual key that is allowed to use this resource. "
            f"See {PERMISSIONS_DOCS_URL}."
        )


class LitellmActionError(ActionExecutionError):
    """An action failed in a way the user who triggered it can act on.

    Port shows the message verbatim, so it names the step that failed and,
    when the proxy sent one, the proxy's own reason.
    """

    @classmethod
    def from_error(
        cls, error: Exception, prefix: str, status_label: str | None = None
    ) -> "LitellmActionError":
        return cls(f"{prefix}: {_error_detail(error)}", status_label=status_label)


MAX_ERROR_DETAIL_LENGTH = 500


def _error_detail(error: Exception) -> str:
    if isinstance(error, httpx.HTTPStatusError):
        return _response_detail(error.response)
    if isinstance(error, httpx.TimeoutException):
        return (
            "LiteLLM did not answer in time, so the request may still have been "
            "carried out. Check LiteLLM before retrying, and raise "
            "OCEAN__CLIENT_TIMEOUT if the call needs longer"
        )
    if isinstance(error, httpx.RequestError):
        return f"could not reach LiteLLM ({type(error).__name__})"
    return str(error)


class ValidationIssue(BaseModel):
    """One entry of a FastAPI 422 body.

    FastAPI can include each rejected `input` value, which may be a header or
    credential from the action's config, so only the location and message are
    read.
    """

    loc: list[str | int] = []
    msg: str

    def describe(self) -> str:
        field = ".".join(str(part) for part in self.loc if part != "body")
        return f"{field}: {self.msg}" if field else self.msg


class ErrorMessage(BaseModel):
    message: str | None = None


class LiteLLMErrorBody(BaseModel):
    """A LiteLLM error body.

    The management routes answer `{"detail": ...}`, the A2A route answers a
    JSON-RPC `{"error": {"message": ...}}`, and the OpenAI-style routes answer
    `{"error": {"message": ...}}` too.
    """

    detail: str | list[ValidationIssue] | dict[str, Any] | None = None
    error: str | ErrorMessage | None = None
    message: str | None = None

    def reason(self) -> str | None:
        if isinstance(self.detail, list):
            return (
                "; ".join(issue.describe() for issue in self.detail)
                or "the request was rejected"
            )
        if isinstance(self.detail, dict):
            return json.dumps(self.detail)
        error = (
            self.error.message if isinstance(self.error, ErrorMessage) else self.error
        )
        return self.detail or error or self.message


def _response_detail(response: httpx.Response) -> str:
    """Read the reason from a LiteLLM error body, or the raw text without one."""
    try:
        reason = LiteLLMErrorBody.model_validate_json(response.content).reason()
    except ValidationError:
        reason = None
    text = reason or response.text.strip()
    if not text:
        return f"HTTP {response.status_code}"
    return f"HTTP {response.status_code}: {text[:MAX_ERROR_DETAIL_LENGTH]}"
