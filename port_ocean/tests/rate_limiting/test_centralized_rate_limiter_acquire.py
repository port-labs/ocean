from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from port_ocean.rate_limiting.centralized_rate_limiter import CentralizedRateLimiter
from port_ocean.rate_limiting.models import (
    CentralizedRateLimitState,
    RateLimitAcquireDecision,
    SyncTier,
)


def _limiter() -> CentralizedRateLimiter:
    return CentralizedRateLimiter("org-test", AsyncMock(), MagicMock())


@pytest.mark.asyncio
async def test_acquire_retries_stale_connection_then_allows() -> None:
    limiter = _limiter()
    allowed = limiter._allow()
    limiter._acquire_with_redis = AsyncMock(  # type: ignore[method-assign]
        side_effect=[RedisConnectionError("connection refused"), allowed]
    )

    result = await limiter.acquire("rest", SyncTier.HIGH)

    assert result.decision == RateLimitAcquireDecision.ALLOW
    assert limiter._acquire_with_redis.await_count == 2


@pytest.mark.asyncio
async def test_acquire_fail_opens_timeout_without_retry() -> None:
    limiter = _limiter()
    limiter._acquire_with_redis = AsyncMock(side_effect=RedisTimeoutError())  # type: ignore[method-assign]

    result = await limiter.acquire("rest", SyncTier.HIGH)

    assert result.decision == RateLimitAcquireDecision.ALLOW
    limiter._acquire_with_redis.assert_awaited_once()


@pytest.mark.asyncio
async def test_acquire_fail_opens_when_retry_also_fails() -> None:
    limiter = _limiter()
    limiter._acquire_with_redis = AsyncMock(  # type: ignore[method-assign]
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
    limiter._acquire_with_redis = AsyncMock(side_effect=RuntimeError("script missing"))  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="script missing"):
        await limiter.acquire("rest", SyncTier.HIGH)

    limiter._acquire_with_redis.assert_awaited_once()


@pytest.mark.asyncio
async def test_acquire_logs_exception_type_when_failing_open() -> None:
    limiter = _limiter()
    limiter._acquire_with_redis = AsyncMock(side_effect=TimeoutError())  # type: ignore[method-assign]

    with patch("port_ocean.rate_limiting.centralized_rate_limiter.logger") as logger:
        result = await limiter.acquire("rest", SyncTier.HIGH)

    assert result.decision == RateLimitAcquireDecision.ALLOW
    logger.warning.assert_called_once()
    kwargs = logger.warning.call_args.kwargs
    assert kwargs["error_type"] == "TimeoutError"
    assert "TimeoutError" in kwargs["error"]


def _limiter_for_publish() -> CentralizedRateLimiter:
    limiter = _limiter()
    limiter._redis_key_for_pool = MagicMock(return_value="ratelimit:org:id:rest")  # type: ignore[method-assign]
    return limiter


@pytest.mark.asyncio
async def test_record_response_retries_stale_connection_then_writes() -> None:
    limiter = _limiter_for_publish()
    limiter._redis.hset = AsyncMock(  # type: ignore[method-assign]
        side_effect=[RedisConnectionError("connection refused"), True]
    )

    await limiter.record_response(
        "rest",
        CentralizedRateLimitState(remaining=1, limit=10),
    )

    assert limiter._redis.hset.await_count == 2


@pytest.mark.asyncio
async def test_record_response_skips_timeout_without_retry() -> None:
    limiter = _limiter_for_publish()
    limiter._redis.hset = AsyncMock(side_effect=RedisTimeoutError())  # type: ignore[method-assign]

    await limiter.record_response(
        "rest",
        CentralizedRateLimitState(remaining=1, limit=10),
    )

    limiter._redis.hset.assert_awaited_once()


@pytest.mark.asyncio
async def test_record_response_skips_when_retry_also_fails() -> None:
    limiter = _limiter_for_publish()
    limiter._redis.hset = AsyncMock(  # type: ignore[method-assign]
        side_effect=[
            RedisConnectionError("connection refused"),
            RedisConnectionError("connection refused"),
        ]
    )

    await limiter.record_response(
        "rest",
        CentralizedRateLimitState(remaining=1, limit=10),
    )

    assert limiter._redis.hset.await_count == 2


@pytest.mark.asyncio
async def test_record_response_logs_and_continues_on_non_connection_errors() -> None:
    limiter = _limiter_for_publish()
    limiter._redis.hset = AsyncMock(side_effect=RuntimeError("readonly replica"))  # type: ignore[method-assign]

    await limiter.record_response(
        "rest",
        CentralizedRateLimitState(remaining=1, limit=10),
    )

    limiter._redis.hset.assert_awaited_once()
