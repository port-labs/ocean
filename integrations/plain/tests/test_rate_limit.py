import time
from datetime import datetime, timezone
from typing import Any
from unittest.mock import MagicMock, patch

import httpx
import pytest
from port_ocean.helpers.retry import RetryConfig, RetryTransport

from plain import rate_limit
from plain.exceptions import PlainHTTPError, PlainRateLimitError

API_URL = "https://core-api.uk.plain.com/graphql/v1"


def _headers(
    remaining: int, reset_in: float = 30.0, limit: int = 1000
) -> dict[str, str]:
    reset_at = datetime.fromtimestamp(time.time() + reset_in, tz=timezone.utc)
    return {
        "x-ratelimit-limit": str(limit),
        "x-ratelimit-remaining": str(remaining),
        "x-ratelimit-reset": reset_at.isoformat(timespec="milliseconds").replace(
            "+00:00", "Z"
        ),
    }


def test_parses_the_rate_limit_headers() -> None:
    status = rate_limit.parse_rate_limit_headers(_headers(remaining=998))
    assert status is not None
    assert (status.limit, status.remaining) == (1000, 998)
    assert 0 < status.reset_at - time.time() <= 30


def test_parses_plains_iso_reset_timestamp() -> None:
    status = rate_limit.parse_rate_limit_headers(
        {
            "x-ratelimit-limit": "1000",
            "x-ratelimit-remaining": "997",
            "x-ratelimit-reset": "2026-12-03T15:48:00.000Z",
        }
    )
    assert status is not None
    assert (
        status.reset_at
        == datetime(2026, 12, 3, 15, 48, tzinfo=timezone.utc).timestamp()
    )


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"x-ratelimit-limit": "1000", "x-ratelimit-remaining": "5"},
        {
            "x-ratelimit-limit": "abc",
            "x-ratelimit-remaining": "5",
            "x-ratelimit-reset": "2026-12-03T15:48:00.000Z",
        },
        {
            "x-ratelimit-limit": "1000",
            "x-ratelimit-remaining": "5",
            "x-ratelimit-reset": "not-a-date",
        },
    ],
)
def test_missing_or_malformed_headers_are_not_parsed(headers: dict[str, str]) -> None:
    assert rate_limit.parse_rate_limit_headers(headers) is None


def test_parse_retry_after() -> None:
    assert rate_limit.parse_retry_after({"retry-after": "12"}) == 12.0
    assert rate_limit.parse_retry_after({"retry-after": "1.5"}) == 1.5
    assert rate_limit.parse_retry_after({}) is None
    assert rate_limit.parse_retry_after({"retry-after": "soon"}) is None
    assert rate_limit.parse_retry_after({"retry-after": "-3"}) is None


def _client(handler: Any) -> Any:
    mock_ocean = MagicMock()
    mock_ocean.integration_config = {
        "api_token": "plainApiKey_test",
        "api_url": API_URL,
    }
    mock_ocean.config.integration.identifier = "plain"
    with patch("plain.client.ocean", mock_ocean):
        from plain.client import PlainClient

        client = PlainClient(http_client=httpx.AsyncClient())
    client._http_client = httpx.AsyncClient(
        transport=RetryTransport(
            wrapped_transport=httpx.MockTransport(handler),
            retry_config=RetryConfig(max_attempts=0, rate_limiter=client.rate_limiter),
        )
    )
    return client


def test_429_is_a_retryable_http_error() -> None:
    from port_ocean.exceptions.webhook_processor import RetryableError

    error = PlainRateLimitError(429, "slow down")
    assert isinstance(error, PlainHTTPError)
    assert isinstance(error, RetryableError)
    assert not isinstance(PlainHTTPError(500, "boom"), RetryableError)


@pytest.mark.asyncio
async def test_client_raises_retryable_error_on_429_only() -> None:
    client_429 = _client(lambda request: httpx.Response(429, text="slow down"))
    with pytest.raises(PlainRateLimitError):
        await client_429.execute("query { ok }")

    client_500 = _client(lambda request: httpx.Response(500, text="boom"))
    with pytest.raises(PlainHTTPError) as caught:
        await client_500.execute("query { ok }")
    assert not isinstance(caught.value, PlainRateLimitError)


@pytest.mark.asyncio
async def test_client_429_carries_retry_after() -> None:
    client = _client(
        lambda request: httpx.Response(
            429, text="slow down", headers={"retry-after": "9"}
        )
    )
    with pytest.raises(PlainRateLimitError) as caught:
        await client.execute("query { ok }")
    assert caught.value.retry_after == 9.0


def _processor() -> Any:
    from webhook_processors.discussion_webhook_processor import (
        DiscussionWebhookProcessor,
    )

    return DiscussionWebhookProcessor(MagicMock())


def test_live_event_processor_retries_only_rate_limit_errors() -> None:
    processor = _processor()
    assert processor.should_retry(PlainRateLimitError(429, "slow down")) is True
    assert processor.should_retry(PlainHTTPError(500, "boom")) is False


@pytest.mark.asyncio
async def test_live_event_retry_uses_plains_retry_after() -> None:
    processor = _processor()
    assert processor.calculate_retry_delay() == processor.initial_retry_delay_seconds
    await processor.on_error(PlainRateLimitError(429, "slow", retry_after=7))
    assert processor.calculate_retry_delay() == 7.0
    await processor.on_error(PlainHTTPError(500, "boom"))
    assert processor.calculate_retry_delay() == processor.initial_retry_delay_seconds


@pytest.mark.asyncio
async def test_live_event_retry_after_is_capped() -> None:
    processor = _processor()
    await processor.on_error(PlainRateLimitError(429, "slow", retry_after=500))
    assert processor.calculate_retry_delay() == 60.0
