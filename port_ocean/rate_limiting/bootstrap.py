from __future__ import annotations

from typing import TYPE_CHECKING

from loguru import logger

from port_ocean.config.settings import CentralizedRateLimiterSettings
from port_ocean.consumers.redis_client import create_redis_client_with_retry
from port_ocean.consumers.redis_connection import RedisConnectionHelper
from port_ocean.rate_limiting.centralized_rate_limiter import CentralizedRateLimiter

if TYPE_CHECKING:
    from port_ocean.ocean import Ocean

# Live-events Redis uses the longer shared startup retries. This connection
# falls back to the local limiter, so a missing Redis must not hold startup.
_RATE_LIMITER_STARTUP_MAX_RETRIES = 2
_RATE_LIMITER_STARTUP_INITIAL_BACKOFF_SECONDS = 1.0
_RATE_LIMITER_STARTUP_EXPONENTIAL_BASE = 2.0
_RATE_LIMITER_STARTUP_CONNECT_TIMEOUT_SECONDS = 1.0
# Shared Redis settings default to 15s for XREADGROUP. HGETALL/EVALSHA here
# should return in milliseconds; 15s held dead sockets through a resync herd.
_RATE_LIMITER_COMMAND_TIMEOUT_SECONDS = 2.0
# Vendor HTTP concurrency is ~10 per pod. Cap Redis so a cron stampede cannot
# open the redis-py default of 100 connections per pod.
_RATE_LIMITER_MAX_CONNECTIONS = 16
# Ping idle sockets before reuse so a long-running pod does not fail-open on
# the first acquire after ElastiCache/NAT dropped the connection.
_RATE_LIMITER_HEALTH_CHECK_INTERVAL_SECONDS = 15.0


async def setup_centralized_rate_limiter(
    app: Ocean,
    settings: CentralizedRateLimiterSettings,
    *,
    org_id: str,
) -> None:
    """Initialize the centralized rate limiter on the Ocean app instance."""
    if app.centralized_rate_limiter is not None:
        logger.warning(
            "Centralized rate limiter is already registered on this Ocean app; "
            "skipping setup_centralized_rate_limiter"
        )
        return

    redis_settings = settings.redis
    redis_helper = RedisConnectionHelper()
    limiter: CentralizedRateLimiter | None = None
    try:
        client_kwargs = redis_helper.client_kwargs(redis_settings)
        client_kwargs["socket_connect_timeout"] = (
            _RATE_LIMITER_STARTUP_CONNECT_TIMEOUT_SECONDS
        )
        client_kwargs["socket_timeout"] = _RATE_LIMITER_COMMAND_TIMEOUT_SECONDS
        client_kwargs["max_connections"] = _RATE_LIMITER_MAX_CONNECTIONS
        client_kwargs["health_check_interval"] = (
            _RATE_LIMITER_HEALTH_CHECK_INTERVAL_SECONDS
        )
        redis_client = await create_redis_client_with_retry(
            redis_settings.url,
            max_retries=_RATE_LIMITER_STARTUP_MAX_RETRIES,
            initial_backoff_seconds=_RATE_LIMITER_STARTUP_INITIAL_BACKOFF_SECONDS,
            exponential_base=_RATE_LIMITER_STARTUP_EXPONENTIAL_BASE,
            **client_kwargs,
        )
        limiter = CentralizedRateLimiter(org_id, redis_client, redis_helper)
        await limiter.initialize()
        app.centralized_rate_limiter = limiter
        logger.info("Centralized rate limiter enabled with Redis")
    except Exception as error:
        # Leave the limiter unset so callers keep the local limiter.
        if limiter is not None:
            await limiter.close()
        else:
            redis_helper.cleanup()
        logger.warning(
            "Failed to connect to centralized rate limiter Redis; using the local rate limiter",
            error=str(error),
        )


async def teardown_centralized_rate_limiter(app: Ocean) -> None:
    """Release Redis resources opened by setup_centralized_rate_limiter."""
    if app.centralized_rate_limiter is not None:
        try:
            await app.centralized_rate_limiter.close()
        except Exception as error:
            logger.warning(
                "Error closing centralized rate limiter Redis client",
                error=str(error),
            )
    app.centralized_rate_limiter = None
