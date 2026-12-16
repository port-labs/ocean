"""LaunchDarkly rate limit wrapper (local limiter + Redis publish).

Quota headers follow LaunchDarkly's account rate limits:
https://launchdarkly.com/docs/home/account/rate-limiting
"""

import time
from types import TracebackType
from typing import Optional
from urllib.parse import urlparse

import httpx
from port_ocean.rate_limiting.models import CentralizedRateLimitState
from port_ocean.rate_limiting.rate_limit_wrapper import RateLimitWrapper

from rate_limiter import LaunchDarklyRateLimiter
from rate_limiter_utils import (
    LaunchDarklyRateLimitInfo,
    LaunchDarklyRateLimiterRequiredHeaders,
)

DEFAULT_429_COOLDOWN_SECONDS = 10.0


def centralized_rate_limit_pool(launchdarkly_url: str) -> str:
    """Redis pool for the LaunchDarkly account behind this host."""
    parsed = urlparse(
        launchdarkly_url if "://" in launchdarkly_url else f"//{launchdarkly_url}"
    )
    return (parsed.hostname or launchdarkly_url).lower()


class LaunchDarklyRateLimitWrapper(RateLimitWrapper):
    """Publishes LaunchDarkly's ten-second quota to the shared pool.

    The route limit is used when the response carries one, else the account's
    global limit. Both reset every ten seconds, so a backoff caused by one
    route ends at the next window.
    """

    def __init__(
        self,
        limiter: LaunchDarklyRateLimiter,
        pool: str,
        fallback_429_cooldown_seconds: float = DEFAULT_429_COOLDOWN_SECONDS,
    ) -> None:
        super().__init__(pool)
        self._limiter = limiter
        self._fallback_429_cooldown_seconds = float(fallback_429_cooldown_seconds)

    def is_rate_limit_response(self, response: httpx.Response) -> bool:
        return response.status_code == httpx.codes.TOO_MANY_REQUESTS

    # Local limiter

    async def _local_acquire(self) -> None:
        await self._limiter.__aenter__()

    async def _local_release(
        self,
        exc_type: Optional[type[BaseException]],
        exc_val: Optional[BaseException],
        exc_tb: Optional[TracebackType],
    ) -> None:
        await self._limiter.__aexit__(exc_type, exc_val, exc_tb)

    async def _local_ingest_response(
        self, response: httpx.Response, context: str
    ) -> None:
        await self._limiter.update_from_headers(response.headers)

    async def _notify_transport_rate_limit_retry(
        self, response: httpx.Response
    ) -> None:
        await self._limiter.update_from_headers(response.headers)

    @property
    def _local_is_close_to_rate_limit(self) -> bool:
        return self._limiter.is_limit_reached

    @property
    def _local_seconds_until_rate_limit_reset(self) -> float:
        return self._limiter.seconds_until_reset

    # Centralized limiter

    def _centralized_is_rate_limited(self, response: httpx.Response) -> bool:
        return self.is_rate_limit_response(response)

    @staticmethod
    def _centralized_state_from_info(
        info: LaunchDarklyRateLimitInfo,
    ) -> CentralizedRateLimitState:
        return CentralizedRateLimitState(
            remaining=info.remaining,
            limit=info.limit,
            reset_at=info.reset_at,
        )

    def _parse_centralized_state(
        self, response: httpx.Response, context: str
    ) -> Optional[CentralizedRateLimitState]:
        parsed = LaunchDarklyRateLimiterRequiredHeaders(**response.headers)
        info = self._limiter._parse_rate_limit_headers(parsed)
        is_limited = self._centralized_is_rate_limited(response)
        if info is None and not is_limited:
            return None

        limit = info.limit if info else None
        remaining = info.remaining if info else None
        reset_at = info.reset_at if info else None

        if is_limited:
            return CentralizedRateLimitState(
                remaining=0,
                limit=limit,
                reset_at=reset_at,
                blocked_until=self._blocked_until(
                    self._limiter._parse_retry_after(parsed),
                    reset_at,
                    time.time(),
                ),
            )
        if info is None:
            return None
        return self._centralized_state_from_info(info)

    def _blocked_until(
        self,
        retry_after: float | None,
        reset_at: float | None,
        now: float,
    ) -> float:
        """``Retry-After``, else the window reset, else the fallback cooldown."""
        if retry_after is not None:
            return now + retry_after
        if reset_at is not None and reset_at > now:
            return reset_at
        return now + self._fallback_429_cooldown_seconds
