"""Track Plain's API rate limit from response headers and pace requests with it.

Plain returns ``x-ratelimit-limit``, ``x-ratelimit-remaining`` and
``x-ratelimit-reset`` (an ISO 8601 timestamp) on every API-key request.

This module is the local limiter. ``PlainRateLimitWrapper`` uses it only when
Ocean's centralized (Redis) rate limiter is not available, for example a
self-hosted installation that runs syncs, live events and actions in one
process. The latest values are kept at module level because syncs and actions
use separate ``PlainClient`` instances in that process. With the centralized
limiter, the quota is shared across pods in Redis instead and this state is not
used for pacing.

Plain's window is anchored to UTC clock minutes and usage fades out linearly:
requests made in a minute count in full until it ends, then count less at a
steady rate over the next 60 seconds. ``x-ratelimit-reset`` is therefore where
the fade starts, not where the budget is back; it is full 60 seconds later.

Resync requests start waiting when less than ``resyncRateLimitReservePercent``
(default 20%) of the budget in ``x-ratelimit-limit`` remains, and once waiting
they wait until 70% (or the reserve, if higher) is back, so they do not stop
again after a few requests. Actions wait only when the budget is used up, and
live events (webhook handling) never wait on it, so they only back off on a
real 429.
"""

import asyncio
import math
import time
from collections.abc import Mapping
from datetime import datetime, timezone

from loguru import logger
from port_ocean.context.event import EventType, event
from port_ocean.context.ocean import ocean
from port_ocean.exceptions.context import (
    EventContextNotFoundError,
    PortOceanContextNotFoundError,
)
from pydantic import BaseModel

from plain.constants import (
    MAX_RESYNC_RATE_LIMIT_RESERVE_PERCENT,
    RATE_LIMIT_FADE_SECONDS,
    RATE_LIMIT_RECOVERY_MARGIN_SECONDS,
    RATE_LIMIT_RESERVE_FRACTION_FOR_RESYNC,
    RATE_LIMIT_RESUME_FRACTION_FOR_RESYNC,
)

LIMIT_HEADER = "x-ratelimit-limit"
REMAINING_HEADER = "x-ratelimit-remaining"
RESET_HEADER = "x-ratelimit-reset"
RETRY_AFTER_HEADER = "retry-after"


class RateLimitStatus(BaseModel):
    limit: int
    remaining: int
    reset_at: float  # epoch seconds: when the usage seen so far starts to fade

    def seconds_until_reset(self) -> float:
        return max(0.0, self.reset_at - time.time())

    @property
    def is_recovered(self) -> bool:
        """The usage seen so far has fully faded out: the whole budget is back."""
        return time.time() >= self.reset_at + RATE_LIMIT_FADE_SECONDS

    def estimated_remaining(self, now: float | None = None) -> float:
        """Best estimate of the requests left, assuming we send nothing meanwhile.

        Before the reset the observed value is used as is (it can only be
        higher in reality). After it, the usage fades linearly over a minute.
        """
        now = time.time() if now is None else now
        if now < self.reset_at:
            return float(self.remaining)
        faded = min(1.0, (now - self.reset_at) / RATE_LIMIT_FADE_SECONDS)
        used = max(0, self.limit - self.remaining)
        return self.limit - used * (1.0 - faded)

    def seconds_until_remaining_at_least(self, threshold: float) -> float:
        """Seconds until the estimate reaches ``threshold`` (0 if it already has)."""
        used = self.limit - self.remaining
        if self.estimated_remaining() >= threshold or used <= 0:
            return 0.0
        needed_fade = 1.0 - (self.limit - threshold) / used
        ready_at = self.reset_at + max(0.0, needed_fade) * RATE_LIMIT_FADE_SECONDS
        return max(0.0, ready_at - time.time())


_latest: RateLimitStatus | None = None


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


def record_rate_limit_headers(headers: Mapping[str, str]) -> None:
    """Store the rate limit from a response.

    A response without usable headers still consumed a request, so while the
    last known usage has not fully faded its ``remaining`` drops by one.
    """
    global _latest
    status = parse_rate_limit_headers(headers)
    if status is None:
        _count_request_without_headers()
        return
    _latest = status


def _count_request_without_headers() -> None:
    status = _latest
    if status is None or status.is_recovered:
        return
    status.remaining = max(0, status.remaining - 1)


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


def get_rate_limit_status() -> RateLimitStatus | None:
    return _latest


def reset_rate_limit_status() -> None:
    global _latest
    _latest = None


def _threshold(status: RateLimitStatus, reserve_fraction: float) -> int:
    return max(1, math.ceil(status.limit * reserve_fraction))


def is_close_to_rate_limit(reserve_fraction: float) -> bool:
    """True when less than ``reserve_fraction`` of the budget is estimated left.

    The threshold is ``reserve_fraction * limit`` requests (at least 1, so a
    fraction of 0 means only an exhausted budget counts).

    Deferred runs send no requests, so ``remaining`` is never refreshed while
    they wait. Instead the fade-out is estimated from the last status, and once
    it is over the run proceeds; its response refreshes the status.
    """
    status = _latest
    if status is None:
        return False
    return status.estimated_remaining() < _threshold(status, reserve_fraction)


def seconds_until_quota_recovers(
    reserve_fraction: float, resume_fraction: float | None = None
) -> float:
    """Seconds to wait when below the ``reserve_fraction`` trigger (0 otherwise).

    The wait lasts until ``resume_fraction`` of the budget is back (the trigger
    itself when not given).
    """
    status = _latest
    if status is None or not is_close_to_rate_limit(reserve_fraction):
        return 0.0
    target = max(
        _threshold(status, reserve_fraction),
        _threshold(status, resume_fraction or 0.0),
    )
    return (
        status.seconds_until_remaining_at_least(target)
        + RATE_LIMIT_RECOVERY_MARGIN_SECONDS
    )


def _is_resync_event() -> bool:
    try:
        return event.event_type == EventType.RESYNC
    except EventContextNotFoundError:
        # Outside an event context (an action run) nothing here paces requests.
        return False


_warned_invalid_reserve: set[str] = set()


def resync_reserve_fraction() -> float:
    """Share of the budget resync requests leave free, from the integration config.

    ``resyncRateLimitReservePercent`` is a whole percent from 0 to 90. A missing,
    non-numeric or out-of-range value falls back to the default (20%), with one
    warning per distinct bad value.
    """
    try:
        raw = ocean.integration_config.get("resync_rate_limit_reserve_percent")
    except PortOceanContextNotFoundError:
        return RATE_LIMIT_RESERVE_FRACTION_FOR_RESYNC
    if raw is None or raw == "":
        return RATE_LIMIT_RESERVE_FRACTION_FOR_RESYNC
    try:
        percent = int(str(raw).strip())
    except ValueError:
        percent = -1
    if (
        isinstance(raw, bool)
        or not 0 <= percent <= MAX_RESYNC_RATE_LIMIT_RESERVE_PERCENT
    ):
        key = repr(raw)
        if key not in _warned_invalid_reserve:
            _warned_invalid_reserve.add(key)
            logger.warning(
                "Invalid resyncRateLimitReservePercent {!r}; it must be a whole "
                "number from 0 to {}. Using the default of {:.0f}%.",
                raw,
                MAX_RESYNC_RATE_LIMIT_RESERVE_PERCENT,
                RATE_LIMIT_RESERVE_FRACTION_FOR_RESYNC * 100,
            )
        return RATE_LIMIT_RESERVE_FRACTION_FOR_RESYNC
    return percent / 100


def resync_resume_fraction(reserve_fraction: float) -> float:
    """Share of the budget a waiting resync waits for: never below its trigger."""
    return max(RATE_LIMIT_RESUME_FRACTION_FOR_RESYNC, reserve_fraction)


async def wait_if_resync_close_to_rate_limit() -> None:
    """Pause a resync request until the quota recovers when it is nearly used up.

    Only resync requests are paced. Live events and everything else outside a
    resync send immediately.
    """
    if not _is_resync_event():
        return
    reserve_fraction = resync_reserve_fraction()
    if not is_close_to_rate_limit(reserve_fraction):
        return
    delay = seconds_until_quota_recovers(
        reserve_fraction, resync_resume_fraction(reserve_fraction)
    )
    if delay <= 0:
        return
    logger.warning(
        "Plain rate limit nearly used up; pausing resync requests for {:.1f}s", delay
    )
    await asyncio.sleep(delay)
