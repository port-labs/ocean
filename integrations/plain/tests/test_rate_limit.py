import time
from datetime import datetime, timezone
from typing import Any, Iterator
from unittest.mock import MagicMock, patch

import httpx
import pytest

from plain import rate_limit
from plain.exceptions import PlainHTTPError

API_URL = "https://core-api.uk.plain.com/graphql/v1"


@pytest.fixture(autouse=True)
def _clean_status() -> Iterator[None]:
    rate_limit.reset_rate_limit_status()
    yield
    rate_limit.reset_rate_limit_status()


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


def test_records_headers_from_a_response() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=998))
    status = rate_limit.get_rate_limit_status()
    assert status is not None
    assert (status.limit, status.remaining) == (1000, 998)
    assert 0 < status.seconds_until_reset() <= 30


def test_parses_plains_iso_reset_timestamp() -> None:
    rate_limit.record_rate_limit_headers(
        {
            "x-ratelimit-limit": "1000",
            "x-ratelimit-remaining": "997",
            "x-ratelimit-reset": "2026-12-03T15:48:00.000Z",
        }
    )
    status = rate_limit.get_rate_limit_status()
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
        {**_headers(5), "x-ratelimit-remaining": "many"},
        {**_headers(5), "x-ratelimit-reset": "soon"},
    ],
)
def test_ignores_missing_or_malformed_headers(headers: dict[str, str]) -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=500))
    before = rate_limit.get_rate_limit_status()
    rate_limit.record_rate_limit_headers(headers)
    assert rate_limit.get_rate_limit_status() == before


def test_not_close_without_any_status() -> None:
    assert rate_limit.is_close_to_rate_limit() is False
    assert rate_limit.seconds_until_rate_limit_reset() == 0.0


def test_not_close_with_plenty_remaining() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=500))
    assert rate_limit.is_close_to_rate_limit() is False
    assert rate_limit.seconds_until_rate_limit_reset() == 0.0


def test_close_when_below_threshold_waits_until_reset() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=5, reset_in=30))
    assert rate_limit.is_close_to_rate_limit() is True
    assert 0 < rate_limit.seconds_until_rate_limit_reset() <= 30


def test_threshold_is_exclusive() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=50))
    assert rate_limit.is_close_to_rate_limit() is False
    rate_limit.record_rate_limit_headers(_headers(remaining=49))
    assert rate_limit.is_close_to_rate_limit() is True


def test_expired_window_lets_the_run_proceed() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=-1))
    assert rate_limit.is_close_to_rate_limit() is False
    assert rate_limit.seconds_until_rate_limit_reset() == 0.0


def _client(handler: Any) -> Any:
    mock_ocean = MagicMock()
    mock_ocean.integration_config = {
        "api_token": "plainApiKey_test",
        "api_url": API_URL,
    }
    mock_ocean.config.integration.identifier = "plain"
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with patch("plain.client.ocean", mock_ocean):
        from plain.client import PlainClient

        return PlainClient(http_client=http_client)


@pytest.mark.asyncio
async def test_client_records_headers_on_success() -> None:
    client = _client(
        lambda request: httpx.Response(
            200, json={"data": {"ok": {}}}, headers=_headers(remaining=42)
        )
    )
    await client.execute("query { ok }")
    status = rate_limit.get_rate_limit_status()
    assert status is not None and status.remaining == 42


@pytest.mark.asyncio
async def test_client_records_headers_on_error_responses() -> None:
    client = _client(
        lambda request: httpx.Response(
            429, text="too many requests", headers=_headers(remaining=0)
        )
    )
    with pytest.raises(PlainHTTPError):
        await client.execute("query { ok }")
    status = rate_limit.get_rate_limit_status()
    assert status is not None and status.remaining == 0
