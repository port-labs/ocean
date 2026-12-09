"""Read Plain's API rate limit headers.

Plain returns ``x-ratelimit-limit``, ``x-ratelimit-remaining`` and
``x-ratelimit-reset`` (an ISO 8601 timestamp) on every API-key request.
``PlainRateLimitWrapper`` publishes them to Ocean's centralized rate limiter,
which paces syncs, live events and actions with its default thresholds.
"""

from collections.abc import Mapping
from datetime import datetime, timezone

from pydantic import BaseModel

LIMIT_HEADER = "x-ratelimit-limit"
REMAINING_HEADER = "x-ratelimit-remaining"
RESET_HEADER = "x-ratelimit-reset"
RETRY_AFTER_HEADER = "retry-after"


class RateLimitStatus(BaseModel):
    limit: int
    remaining: int
    reset_at: float  # epoch seconds


def _parse_reset(value: str) -> float | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def parse_rate_limit_headers(headers: Mapping[str, str]) -> RateLimitStatus | None:
    """Read Plain's rate limit headers; ``None`` when any is missing or malformed."""
    limit, remaining, reset = (
        headers.get(LIMIT_HEADER),
        headers.get(REMAINING_HEADER),
        headers.get(RESET_HEADER),
    )
    reset_at = _parse_reset(reset) if reset is not None else None
    try:
        limit_value = int(limit) if limit is not None else None
        remaining_value = int(remaining) if remaining is not None else None
    except ValueError:
        return None
    if limit_value is None or remaining_value is None or reset_at is None:
        return None
    return RateLimitStatus(
        limit=limit_value, remaining=remaining_value, reset_at=reset_at
    )


def parse_retry_after(headers: Mapping[str, str]) -> float | None:
    """Seconds from a ``retry-after`` header; ``None`` if absent or not a number."""
    value = headers.get(RETRY_AFTER_HEADER)
    if value is None:
        return None
    try:
        seconds = float(value)
    except ValueError:
        return None
    return seconds if seconds >= 0 else None
