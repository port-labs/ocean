from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from port_ocean.rate_limiting.centralized_rate_limiter import CentralizedRateLimiter
from port_ocean.rate_limiting.models import RateLimitAcquireDecision, SyncTier


def _limiter() -> CentralizedRateLimiter:
    return CentralizedRateLimiter("org-test", AsyncMock(), MagicMock())


@pytest.mark.asyncio
async def test_acquire_retries_stale_connection_then_allows() -> None:
    limiter = _limiter()
    allowed = limiter._allow()
    limiter._acquire_with_redis = AsyncMock(
        side_effect=[RedisConnectionError("connection refused"), allowed]
    )

    result = await limiter.acquire("rest", SyncTier.HIGH)

    assert result.decision == RateLimitAcquireDecision.ALLOW
    assert limiter._acquire_with_redis.await_count == 2


@pytest.mark.asyncio
async def test_acquire_fail_opens_timeout_without_retry() -> None:
    limiter = _limiter()
    limiter._acquire_with_redis = AsyncMock(side_effect=RedisTimeoutError())

    result = await limiter.acquire("rest", SyncTier.HIGH)

    assert result.decision == RateLimitAcquireDecision.ALLOW
    limiter._acquire_with_redis.assert_awaited_once()


@pytest.mark.asyncio
async def test_acquire_fail_opens_when_retry_also_fails() -> None:
    limiter = _limiter()
    limiter._acquire_with_redis = AsyncMock(
        side_effect=[
            RedisConnectionError("connection refused"),
            RedisConnectionError("connection refused"),
        ]
    )

    result = await limiter.acquire("rest", SyncTier.HIGH)

    assert result.decision == RateLimitAcquireDecision.ALLOW
    assert limiter._acquire_with_redis.await_count == 2


@pytest.mark.asyncio
async def test_acquire_propagates_non_connection_errors() -> None:
    limiter = _limiter()
    limiter._acquire_with_redis = AsyncMock(side_effect=RuntimeError("script missing"))

    with pytest.raises(RuntimeError, match="script missing"):
        await limiter.acquire("rest", SyncTier.HIGH)

    limiter._acquire_with_redis.assert_awaited_once()


@pytest.mark.asyncio
async def test_acquire_logs_exception_type_when_failing_open() -> None:
    limiter = _limiter()
    limiter._acquire_with_redis = AsyncMock(side_effect=TimeoutError())

    with patch("port_ocean.rate_limiting.centralized_rate_limiter.logger") as logger:
        result = await limiter.acquire("rest", SyncTier.HIGH)

    assert result.decision == RateLimitAcquireDecision.ALLOW
    logger.warning.assert_called_once()
    kwargs = logger.warning.call_args.kwargs
    assert kwargs["error_type"] == "TimeoutError"
    assert "TimeoutError" in kwargs["error"]
