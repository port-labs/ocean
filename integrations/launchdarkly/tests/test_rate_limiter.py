import httpx
import pytest

from rate_limiter import LaunchDarklyRateLimiter
from rate_limiter_utils import LaunchDarklyRateLimiterRequiredHeaders

NOW_SECONDS = 1_000_000.0


def _headers(**kwargs: str | None) -> LaunchDarklyRateLimiterRequiredHeaders:
    raw: dict[str, str] = {}
    field_to_alias = {
        "route_limit": "x-ratelimit-route-limit",
        "route_remaining": "x-ratelimit-route-remaining",
        "global_limit": "x-ratelimit-global-limit",
        "global_remaining": "x-ratelimit-global-remaining",
        "reset": "x-ratelimit-reset",
        "retry_after": "retry-after",
    }
    for key, alias in field_to_alias.items():
        value = kwargs.get(key)
        if value is not None:
            raw[alias] = value
    return LaunchDarklyRateLimiterRequiredHeaders(**raw)


def test_parse_rate_limit_headers_prefers_route_quota() -> None:
    limiter = LaunchDarklyRateLimiter()
    info = limiter._parse_rate_limit_headers(
        _headers(
            route_limit="20",
            route_remaining="7",
            global_limit="100",
            global_remaining="90",
            reset=str(int((NOW_SECONDS + 10) * 1000)),
        )
    )
    assert info is not None
    assert info.limit == 20
    assert info.remaining == 7
    assert info.reset_at == NOW_SECONDS + 10


def test_parse_rate_limit_headers_uses_global_without_route() -> None:
    limiter = LaunchDarklyRateLimiter()
    info = limiter._parse_rate_limit_headers(
        _headers(global_limit="100", global_remaining="90")
    )
    assert info is not None
    assert info.limit == 100
    assert info.remaining == 90


def test_parse_rate_limit_headers_returns_none_without_quota() -> None:
    limiter = LaunchDarklyRateLimiter()
    assert limiter._parse_rate_limit_headers(_headers()) is None


def test_parse_retry_after() -> None:
    limiter = LaunchDarklyRateLimiter()
    assert limiter._parse_retry_after(_headers(retry_after="5")) == 5.0
    assert limiter._parse_retry_after(_headers(retry_after="-1")) is None


@pytest.mark.asyncio
async def test_update_from_headers_uses_parser() -> None:
    limiter = LaunchDarklyRateLimiter()
    response = httpx.Response(
        200,
        headers={
            "x-ratelimit-route-limit": "20",
            "x-ratelimit-route-remaining": "1",
            "x-ratelimit-reset": str(int((NOW_SECONDS + 10) * 1000)),
        },
    )
    await limiter.update_from_headers(response.headers)
    assert limiter._limit == 20
    assert limiter._remaining == 1
