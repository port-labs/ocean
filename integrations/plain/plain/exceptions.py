import json
import re
from typing import Any

from port_ocean.exceptions.webhook_processor import RetryableError

_MISSING_PERMISSION = re.compile(r'missing "([^"]+)"')


class PlainGraphQLError(Exception):
    """Raised when Plain returns a GraphQL ``errors`` array."""

    def __init__(self, errors: list[dict[str, Any]]) -> None:
        self.errors = errors
        super().__init__(_format_graphql_errors(errors))


class PlainEntityNotFoundError(PlainGraphQLError):
    """Raised when a single-entity query returns ``null`` for the requested id."""

    def __init__(self, label: str, entity_id: str) -> None:
        super().__init__([{"message": f"Plain {label} '{entity_id}' was not found"}])


class PlainHTTPError(Exception):
    """Raised when Plain returns a non-2xx response before GraphQL parsing."""

    def __init__(self, status_code: int, body: str) -> None:
        self.status_code = status_code
        self.body = body
        detail = body.strip() or "empty body"
        super().__init__(f"Plain API HTTP {status_code}: {detail}")


class PlainRateLimitError(PlainHTTPError, RetryableError):
    """Raised when Plain still answers 429 after the HTTP layer's own retries.

    It is a ``RetryableError`` so a live event that hits it is retried by the
    webhook manager instead of being dropped. ``retry_after`` is Plain's own
    wait (the ``retry-after`` header), the most accurate one after a 429.
    """

    def __init__(
        self, status_code: int, body: str, retry_after: float | None = None
    ) -> None:
        super().__init__(status_code, body)
        self.retry_after = retry_after


class PlainMutationError(Exception):
    """Raised when a Plain mutation payload carries an ``error`` object."""

    def __init__(self, error: dict[str, Any]) -> None:
        self.error = error
        self.code = str(error.get("code") or "")
        self.permission_denials = [
            str(denial["permission"])
            for denial in error.get("permissionDenials") or []
            if isinstance(denial, dict) and denial.get("permission")
        ]
        super().__init__(_format_mutation_error(error))


def missing_permission_names(payload: Any) -> list[str]:
    """Return permission names from Plain's insufficient-permission errors."""
    found: list[str] = []
    for message in _error_messages(payload):
        for name in _MISSING_PERMISSION.findall(message):
            if name not in found:
                found.append(name)
    return found


def _error_messages(payload: Any) -> list[str]:
    if isinstance(payload, str):
        try:
            parsed = json.loads(payload)
        except ValueError:
            return [payload]
        return _error_messages(parsed)
    if isinstance(payload, dict):
        messages: list[str] = []
        message = payload.get("message")
        if isinstance(message, str):
            messages.append(message)
        errors = payload.get("errors")
        if errors is not None:
            messages.extend(_error_messages(errors))
        return messages
    if isinstance(payload, list):
        collected: list[str] = []
        for item in payload:
            collected.extend(_error_messages(item))
        return collected
    return []


def _format_graphql_errors(errors: list[dict[str, Any]]) -> str:
    messages: list[str] = []
    for error in errors:
        if not isinstance(error, dict):
            continue
        messages.append(str(error.get("message") or "Unknown GraphQL error"))
    return "; ".join(messages) if messages else "Unknown GraphQL error"


def _format_mutation_error(error: dict[str, Any]) -> str:
    message = str(error.get("message") or "Unknown Plain mutation error").rstrip(".")
    details = [
        f"{field.get('field')}: {field.get('message')}"
        for field in error.get("fields") or []
        if isinstance(field, dict) and field.get("message")
    ]
    if details:
        message = f"{message} ({'; '.join(details)})"
    denied = [
        str(denial["permission"])
        for denial in error.get("permissionDenials") or []
        if isinstance(denial, dict) and denial.get("permission")
    ]
    # Plain's own message usually already names the missing permission.
    if denied and not all(f'"{name}"' in message for name in denied):
        message = (
            f"{message}. The Plain API key is missing the "
            + ", ".join(f'"{name}"' for name in denied)
            + " permission"
            + ("s" if len(denied) > 1 else "")
        )
    return message
