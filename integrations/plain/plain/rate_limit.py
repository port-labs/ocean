"""Track Plain's API rate limit from response headers and pace requests with it.

Plain returns ``x-ratelimit-limit``, ``x-ratelimit-remaining`` and
``x-ratelimit-reset`` (an ISO 8601 timestamp) on every API-key request. The
latest values are kept at module level because syncs and actions use separate
``PlainClient`` instances that share one API key, so they share one quota.

Thresholds are a share of the budget Plain reports in ``x-ratelimit-limit``:
actions wait for the window to reset below 10% remaining and resync requests
below 20%. Live events (webhook handling) never wait on it, so they only back
off on a real 429.
"""

import asyncio
import math
import time
from collections.abc import Mapping
from datetime import datetime, timezone

from loguru import logger
from port_ocean.context.event import EventType, event
from port_ocean.exceptions.context import EventContextNotFoundError
from pydantic import BaseModel

from plain.constants import RATE_LIMIT_RESERVE_FRACTION_FOR_RESYNC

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
    """Store the rate limit from a response.

    A response without usable headers still consumed a request, so while the
    last known window is still open its ``remaining`` drops by one.
    """
    global _latest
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
        limit_value = remaining_value = None
    if limit_value is None or remaining_value is None or reset_at is None:
        _count_request_without_headers()
        return
    _latest = RateLimitStatus(
        limit=limit_value, remaining=remaining_value, reset_at=reset_at
    )


def _count_request_without_headers() -> None:
    status = _latest
    if status is None or status.is_expired:
        return
    status.remaining = max(0, status.remaining - 1)


def get_rate_limit_status() -> RateLimitStatus | None:
    return _latest


def reset_rate_limit_status() -> None:
    global _latest
    _latest = None


def is_close_to_rate_limit(reserve_fraction: float) -> bool:
    """True when less than ``reserve_fraction`` of the budget is left in the window.

    The threshold is ``reserve_fraction * limit`` requests (at least 1, so a
    fraction of 0 means only an exhausted window counts).

    Deferred runs send no requests, so ``remaining`` is never refreshed while
    they wait. Once the window has reset, let the run proceed; its response
    refreshes the status.
    """
    status = _latest
    if status is None or status.is_expired:
        return False
    return status.remaining < max(1, math.ceil(status.limit * reserve_fraction))


def seconds_until_rate_limit_reset(reserve_fraction: float) -> float:
    """Seconds to wait for the window to reset, or 0 when below no threshold."""
    status = _latest
    if status is None or not is_close_to_rate_limit(reserve_fraction):
        return 0.0
    return status.seconds_until_reset()


def _is_resync_event() -> bool:
    try:
        return event.event_type == EventType.RESYNC
    except EventContextNotFoundError:
        # Outside an event context (an action run) nothing here paces requests.
        return False


async def wait_if_resync_close_to_rate_limit() -> None:
    """Pause a resync request until the window resets when quota is nearly used up.

    Only resync requests are paced. Live events and everything else outside a
    resync send immediately.
    """
    if not _is_resync_event():
        return
    if not is_close_to_rate_limit(RATE_LIMIT_RESERVE_FRACTION_FOR_RESYNC):
        return
    delay = seconds_until_rate_limit_reset(RATE_LIMIT_RESERVE_FRACTION_FOR_RESYNC)
    if delay <= 0:
        return
    logger.warning(
        "Plain rate limit nearly used up; pausing resync requests for {:.1f}s", delay
    )
    await asyncio.sleep(delay)
