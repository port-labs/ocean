"""Track Plain's API rate limit from response headers.

Plain returns ``x-ratelimit-limit``, ``x-ratelimit-remaining`` and
``x-ratelimit-reset`` (an ISO 8601 timestamp) on every API-key request. The
latest values are kept at module level because syncs and actions use separate
``PlainClient`` instances that share one API key, so they share one quota.
"""

import time
from collections.abc import Mapping
from datetime import datetime, timezone

from pydantic import BaseModel

from plain.constants import MIN_REMAINING_RATE_LIMIT_FOR_ACTIONS

LIMIT_HEADER = "x-ratelimit-limit"
REMAINING_HEADER = "x-ratelimit-remaining"
RESET_HEADER = "x-ratelimit-reset"


class RateLimitStatus(BaseModel):
    limit: int
    remaining: int
    reset_at: float  # epoch seconds

    def seconds_until_reset(self) -> float:
        return max(0.0, self.reset_at - time.time())

    @property
    def is_expired(self) -> bool:
        return self.reset_at <= time.time()


_latest: RateLimitStatus | None = None


def _parse_reset(value: str) -> float | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def record_rate_limit_headers(headers: Mapping[str, str]) -> None:
    """Store the rate limit from a response; ignore responses without it."""
    global _latest
    limit, remaining, reset = (
        headers.get(LIMIT_HEADER),
        headers.get(REMAINING_HEADER),
        headers.get(RESET_HEADER),
    )
    if limit is None or remaining is None or reset is None:
        return
    reset_at = _parse_reset(reset)
    try:
        limit_value, remaining_value = int(limit), int(remaining)
    except ValueError:
        return
    if reset_at is None:
        return
    _latest = RateLimitStatus(
        limit=limit_value, remaining=remaining_value, reset_at=reset_at
    )


def get_rate_limit_status() -> RateLimitStatus | None:
    return _latest


def reset_rate_limit_status() -> None:
    global _latest
    _latest = None


def is_close_to_rate_limit(
    min_remaining: int = MIN_REMAINING_RATE_LIMIT_FOR_ACTIONS,
) -> bool:
    """True when too little quota is left to start an action.

    Deferred actions send no requests, so ``remaining`` is never refreshed while
    they wait. Once the window has reset, let the run proceed; its response
    refreshes the status.
    """
    status = _latest
    if status is None or status.is_expired:
        return False
    return status.remaining < min_remaining


def seconds_until_rate_limit_reset() -> float:
    status = _latest
    if status is None or not is_close_to_rate_limit():
        return 0.0
    return status.seconds_until_reset()
