import asyncio
import time
from typing import Any

import httpx
from loguru import logger

from rate_limiter_utils import (
    LaunchDarklyRateLimitInfo,
    LaunchDarklyRateLimiterRequiredHeaders,
    quota_from_headers,
    reset_at_from_headers,
    retry_after_seconds,
)


class LaunchDarklyRateLimiter:
    """
    An asynchronous, self-contained rate limiter for the LaunchDarkly API client.

    This class uses a context manager to automatically handle rate limiting by
    proactively sleeping when request limits are low and reactively retrying
    with backoff on 429 Too Many Requests responses.
    """

    def __init__(
        self,
        max_concurrent: int = 5,
        minimum_limit_remaining: int = 1,
    ) -> None:
        """
        Initializes the rate limiter.

        Args:
            max_concurrent: Max number of concurrent in-flight requests.
            minimum_limit_remaining: Proactively sleep if remaining requests fall
                below this number.
        """
        self._minimum_limit_remaining = minimum_limit_remaining

        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._lock = asyncio.Lock()

        self._limit: int | None = None
        self._remaining: int | None = None
        self._reset_time: float | None = None

    @property
    def seconds_until_reset(self) -> float:
        """Calculates the time in seconds until the rate limit window resets."""
        if self._reset_time:
            return max(0.0, float(self._reset_time) - time.time())
        logger.debug("Rate limit reset time is not set")
        return 0.0

    @property
    def is_limit_reached(self) -> bool:
        return (
            self._remaining is not None
            and self._remaining <= self._minimum_limit_remaining
        )

    async def __aenter__(self) -> "LaunchDarklyRateLimiter":
        """Acquires semaphore and proactively sleeps if the rate limit is low."""
        await self._semaphore.acquire()

        async with self._lock:
            if self._remaining and self._remaining <= self._minimum_limit_remaining:
                sleep_duration = self.seconds_until_reset
                if sleep_duration > 0:
                    logger.debug(
                        f"Proactively sleeping for {sleep_duration:.2f}s as rate limit "
                        f"remaining ({self._remaining}) is near threshold "
                        f"({self._minimum_limit_remaining})."
                    )
                    await asyncio.sleep(sleep_duration)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: Any | None,
    ) -> None:
        """
        Ensuring the semaphore is always released
        """
        self._semaphore.release()

    def _parse_rate_limit_headers(
        self, headers: LaunchDarklyRateLimiterRequiredHeaders
    ) -> LaunchDarklyRateLimitInfo | None:
        limit, remaining = quota_from_headers(headers)
        reset_at = reset_at_from_headers(headers)
        if limit is None and remaining is None and reset_at is None:
            return None
        return LaunchDarklyRateLimitInfo(
            limit=limit, remaining=remaining, reset_at=reset_at
        )

    def _parse_retry_after(
        self, headers: LaunchDarklyRateLimiterRequiredHeaders
    ) -> float | None:
        return retry_after_seconds(headers)

    async def update_from_headers(self, headers: httpx.Headers) -> None:
        """
        Updates the internal rate limit status from response headers. This should
        be called by the client after every request.
        """
        async with self._lock:
            try:
                parsed = LaunchDarklyRateLimiterRequiredHeaders(**headers)
                info = self._parse_rate_limit_headers(parsed)
                if (
                    info is None
                    or info.limit is None
                    or info.remaining is None
                    or info.reset_at is None
                ):
                    return
                self._limit = info.limit
                self._remaining = info.remaining
                self._reset_time = info.reset_at
                logger.debug(
                    f"LaunchDarkly rate limit updated. "
                    f"Remaining: {self._remaining}. "
                    f"Limit: {self._limit}. "
                    f"Resets in {self.seconds_until_reset:.2f}s."
                )

            except (ValueError, TypeError) as e:
                logger.warning(f"Could not parse LaunchDarkly rate limit headers: {e}")
