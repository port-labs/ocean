from typing import Any

import httpx
from port_ocean.exceptions.execution_manager import ActionExecutionError

from clients.retry_transport import is_rate_limit_response

MAX_REASON_LENGTH = 500


class CopilotActionError(ActionExecutionError):
    """An action failed in a way the user who triggered it can act on. Port shows the message."""

    @classmethod
    def from_response(
        cls, response: httpx.Response, prefix: str, status_label: str | None = None
    ) -> "CopilotActionError":
        """Build the message from GitHub's error body: ``<prefix>: <GitHub's reason>``."""
        body = _json_object(response)
        reason = (
            _github_reason(body)
            or response.text.strip()[:MAX_REASON_LENGTH]
            or f"HTTP {response.status_code}"
        )
        message = f"{prefix}: {reason}"
        if hint := _hint(response, body):
            message = f"{message.rstrip('.')}. {hint}"
        return cls(message, status_label=status_label)


def _json_object(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _error_entries(body: dict[str, Any]) -> list[Any]:
    errors = body.get("errors")
    if isinstance(errors, dict):
        return [errors]
    return errors if isinstance(errors, list) else []


def _github_reason(body: dict[str, Any]) -> str:
    top_level = body.get("message")
    reasons = [top_level] if isinstance(top_level, str) and top_level else []
    for error in _error_entries(body):
        message = error.get("message") if isinstance(error, dict) else error
        if isinstance(message, str) and message and message != top_level:
            reasons.append(message)
    return "; ".join(reasons)


def _error_codes(body: dict[str, Any]) -> list[str]:
    # GitHub's docs don't say whether error_code is top level or under "errors".
    return [
        entry["error_code"]
        for entry in [body, *_error_entries(body)]
        if isinstance(entry, dict) and isinstance(entry.get("error_code"), str)
    ]


def _hint(response: httpx.Response, body: dict[str, Any]) -> str | None:
    if is_rate_limit_response(response):
        return "GitHub's rate limit was still exceeded."
    if response.status_code == 401:
        return "GitHub rejected githubToken."
    if response.status_code == 403:
        return (
            "The token needs the repository permission 'Agent tasks: Read and write', "
            "and the account a Copilot Business or Enterprise plan."
        )
    # Other error codes name something else that is missing, such as the custom agent.
    if response.status_code == 404 and set(_error_codes(body)) <= {"not_found"}:
        return "The repository name is wrong or the token has no access to it."
    return None
