"""Plain rate limit wrapper: Ocean's centralized (Redis) limiter or the local one.

Syncs, live events and actions share one Plain quota per API key. With the
centralized limiter every pod publishes Plain's ``x-ratelimit-*`` headers to one
Redis pool and waits on it before each request, so the quota is coordinated
across pods. Without it, the local limiter in ``plain.rate_limit`` paces the
requests of this process.

The resync reserve (``resyncRateLimitReservePercent``) applies in both modes.
The centralized limiter backs a full resync off once the remaining share of
``limit`` drops to ``LOW_REMAINING_RATIO_CEILING``, while live events and
actions back off only when ``remaining`` is 0. To make a full resync back off at
the configured reserve instead, the limit published to the pool is scaled so
that ``remaining / published_limit <= ceiling`` exactly when
``remaining <= reserve * limit``. ``remaining`` itself is published unchanged,
so live events and actions still wait only for an exhausted budget or a 429.
"""

import time
from http import HTTPStatus
from types import TracebackType
from typing import Optional

import httpx
from port_ocean.rate_limiting.models import CentralizedRateLimitState
from port_ocean.rate_limiting.pool_state_utils import LOW_REMAINING_RATIO_CEILING
from port_ocean.rate_limiting.rate_limit_wrapper import RateLimitWrapper

from plain import rate_limit
from plain.constants import RATE_LIMIT_POOL, RATE_LIMIT_RESERVE_FRACTION_FOR_ACTIONS


def published_limit(limit: int, reserve_fraction: float) -> int:
    """The limit to publish so a full resync backs off at ``reserve_fraction``.

    At least 1: the centralized limiter ignores a limit of 0, which would stop
    even an exhausted budget from holding anyone back.
    """
    return max(1, round(limit * reserve_fraction / LOW_REMAINING_RATIO_CEILING))


class PlainRateLimitWrapper(RateLimitWrapper):
    def __init__(self, pool: str = RATE_LIMIT_POOL) -> None:
        super().__init__(pool)

    # Local limiter (no centralized limiter available)

    async def _local_acquire(self) -> None:
        await rate_limit.wait_if_resync_close_to_rate_limit()

    async def _local_release(
        self,
        exc_type: Optional[type[BaseException]],
        exc_val: Optional[BaseException],
        exc_tb: Optional[TracebackType],
    ) -> None:
        return None

    async def _local_ingest_response(
        self, response: httpx.Response, context: str
    ) -> None:
        rate_limit.record_rate_limit_headers(response.headers)

    async def _notify_transport_rate_limit_retry(
        self, response: httpx.Response
    ) -> None:
        # The response was already recorded by _local_ingest_response.
        return None

    @property
    def _local_is_close_to_rate_limit(self) -> bool:
        return rate_limit.is_close_to_rate_limit(
            RATE_LIMIT_RESERVE_FRACTION_FOR_ACTIONS
        )

    @property
    def _local_seconds_until_rate_limit_reset(self) -> float:
        return rate_limit.seconds_until_quota_recovers(
            RATE_LIMIT_RESERVE_FRACTION_FOR_ACTIONS
        )

    # Centralized limiter

    def _parse_centralized_state(
        self, response: httpx.Response, context: str
    ) -> Optional[CentralizedRateLimitState]:
        status = rate_limit.parse_rate_limit_headers(response.headers)
        rate_limited = self._centralized_is_rate_limited(response)
        if status is None and not rate_limited:
            return None
        blocked_until = None
        if rate_limited:
            retry_after = rate_limit.parse_retry_after(response.headers)
            if retry_after is not None:
                blocked_until = time.time() + retry_after
            # Otherwise Ocean holds the pool for its default block (one minute,
            # the length of Plain's window).
        if status is None:
            # A 429 without quota headers still blocks every pod; the last
            # published quota is left as it is.
            return CentralizedRateLimitState(blocked_until=blocked_until)
        # Core's backoff ceilings are fixed module constants (pool_state_utils
        # LOW_REMAINING_RATIO_CEILING / MEDIUM_REMAINING_RATIO_CEILING), so the
        # resync reserve is applied by scaling the published limit. This relies on
        # core using `limit` only for the tier check. A cleaner follow-up would be
        # a core change letting a RateLimitWrapper supply its own backoff ceiling
        # (published into the pool state and used by PoolRedisState.should_back_off),
        # which would also let GitHub's resyncRatelimitReservationThreshold work
        # with the centralized limiter.
        return CentralizedRateLimitState(
            remaining=status.remaining,
            limit=published_limit(status.limit, rate_limit.resync_reserve_fraction()),
            reset_at=status.reset_at,
            blocked_until=blocked_until,
        )

    def _centralized_is_rate_limited(self, response: httpx.Response) -> bool:
        return response.status_code == HTTPStatus.TOO_MANY_REQUESTS
