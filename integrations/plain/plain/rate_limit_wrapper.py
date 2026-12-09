"""Plain rate limit wrapper for Ocean's centralized (Redis) rate limiter.

Syncs, live events and actions share one Plain quota per API key. Every pod
publishes Plain's ``x-ratelimit-*`` headers to one Redis pool and waits on it
before each request, with Ocean's default thresholds. A 429 blocks the pool for
Ocean's default period. Without the centralized limiter nothing paces requests
here; the HTTP transport's own retries still apply.
"""

from http import HTTPStatus
from types import TracebackType
from typing import Optional

import httpx
from port_ocean.rate_limiting.models import CentralizedRateLimitState
from port_ocean.rate_limiting.rate_limit_wrapper import RateLimitWrapper

from plain import rate_limit
from plain.constants import RATE_LIMIT_POOL


class PlainRateLimitWrapper(RateLimitWrapper):
    def __init__(self, pool: str = RATE_LIMIT_POOL) -> None:
        super().__init__(pool)

    # No local limiter

    async def _local_acquire(self) -> None:
        return None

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
        return None

    async def _notify_transport_rate_limit_retry(
        self, response: httpx.Response
    ) -> None:
        return None

    @property
    def _local_is_close_to_rate_limit(self) -> bool:
        return False

    @property
    def _local_seconds_until_rate_limit_reset(self) -> float:
        return 0.0

    # Centralized limiter

    def _parse_centralized_state(
        self, response: httpx.Response, context: str
    ) -> Optional[CentralizedRateLimitState]:
        status = rate_limit.parse_rate_limit_headers(response.headers)
        if status is None:
            # A 429 without quota headers still blocks every pod, with Ocean's
            # default period.
            if self._centralized_is_rate_limited(response):
                return CentralizedRateLimitState()
            return None
        return CentralizedRateLimitState(
            remaining=status.remaining,
            limit=status.limit,
            reset_at=status.reset_at,
        )

    def _centralized_is_rate_limited(self, response: httpx.Response) -> bool:
        return response.status_code == HTTPStatus.TOO_MANY_REQUESTS
