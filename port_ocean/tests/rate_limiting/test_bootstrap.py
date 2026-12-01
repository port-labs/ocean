from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from port_ocean.ocean import Ocean
from port_ocean.rate_limiting.bootstrap import (
    setup_centralized_rate_limiter,
    teardown_centralized_rate_limiter,
)
from port_ocean.rate_limiting.centralized_rate_limiter import CentralizedRateLimiter


def _limiter(redis_client: AsyncMock) -> CentralizedRateLimiter:
    return CentralizedRateLimiter("org-test", redis_client, MagicMock())


def _app(limiter: CentralizedRateLimiter | None) -> Ocean:
    return cast(Ocean, SimpleNamespace(centralized_rate_limiter=limiter))


@pytest.mark.asyncio
async def test_teardown_closes_redis_and_clears_app_limiter() -> None:
    redis_client = AsyncMock()
    app = _app(_limiter(redis_client))

    await teardown_centralized_rate_limiter(app)

    redis_client.aclose.assert_awaited_once()
    assert app.centralized_rate_limiter is None


@pytest.mark.asyncio
async def test_setup_skips_when_limiter_already_registered() -> None:
    existing = _limiter(AsyncMock())
    app = _app(existing)
    settings = MagicMock()

    with (
        patch("port_ocean.rate_limiting.bootstrap.logger") as logger,
        patch(
            "port_ocean.rate_limiting.bootstrap.create_redis_client_with_retry",
            new_callable=AsyncMock,
        ) as connect,
    ):
        await setup_centralized_rate_limiter(app, settings, org_id="org-new")

    connect.assert_not_awaited()
    logger.warning.assert_called_once()
    assert app.centralized_rate_limiter is existing


@pytest.mark.asyncio
async def test_setup_leaves_limiter_unset_when_redis_connect_fails() -> None:
    app = _app(None)
    settings = MagicMock()

    with (
        patch("port_ocean.rate_limiting.bootstrap.RedisConnectionHelper") as helper_cls,
        patch(
            "port_ocean.rate_limiting.bootstrap.create_redis_client_with_retry",
            new_callable=AsyncMock,
            side_effect=ConnectionError("down"),
        ) as connect,
    ):
        helper_cls.return_value.client_kwargs.return_value = {}
        await setup_centralized_rate_limiter(app, settings, org_id="org-down")

    connect.assert_awaited_once_with(
        settings.redis.url,
        max_retries=2,
        initial_backoff_seconds=1.0,
        exponential_base=2.0,
        socket_connect_timeout=1.0,
        socket_timeout=2.0,
        max_connections=16,
        health_check_interval=15.0,
    )
    assert app.centralized_rate_limiter is None
    helper_cls.return_value.cleanup.assert_called_once()


@pytest.mark.asyncio
async def test_teardown_noop_when_limiter_unset() -> None:
    app = _app(None)
    await teardown_centralized_rate_limiter(app)
    assert app.centralized_rate_limiter is None
