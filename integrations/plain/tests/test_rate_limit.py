import time
from datetime import datetime, timezone
from typing import Any, Iterator
from unittest.mock import MagicMock, PropertyMock, patch

import httpx
import pytest
from port_ocean.context.event import EventType
from port_ocean.exceptions.context import EventContextNotFoundError

from plain import rate_limit
from plain.constants import (
    RATE_LIMIT_RESERVE_FRACTION_FOR_ACTIONS as ACTIONS,
    RATE_LIMIT_RESERVE_FRACTION_FOR_RESYNC as RESYNC,
)
from plain.exceptions import PlainHTTPError, PlainRateLimitError

API_URL = "https://core-api.uk.plain.com/graphql/v1"

# With the 1000-request budget used by _headers: 10% and 20% of it.
ACTIONS_MIN = 100
RESYNC_MIN = 200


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
def test_missing_or_malformed_headers_count_one_request_in_the_open_window(
    headers: dict[str, str],
) -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=500))
    rate_limit.record_rate_limit_headers(headers)
    status = rate_limit.get_rate_limit_status()
    assert status is not None
    assert (status.limit, status.remaining) == (1000, 499)


def test_headerless_responses_never_go_below_zero() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=1))
    for _ in range(3):
        rate_limit.record_rate_limit_headers({})
    status = rate_limit.get_rate_limit_status()
    assert status is not None and status.remaining == 0


def test_headerless_response_does_not_touch_an_expired_window() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=500, reset_in=-1))
    rate_limit.record_rate_limit_headers({})
    status = rate_limit.get_rate_limit_status()
    assert status is not None and status.remaining == 500


def test_headerless_response_without_any_status_stays_unknown() -> None:
    rate_limit.record_rate_limit_headers({})
    assert rate_limit.get_rate_limit_status() is None


def test_not_close_without_any_status() -> None:
    assert rate_limit.is_close_to_rate_limit(ACTIONS) is False
    assert rate_limit.seconds_until_rate_limit_reset(ACTIONS) == 0.0


def test_not_close_with_plenty_remaining() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=500))
    assert rate_limit.is_close_to_rate_limit(ACTIONS) is False
    assert rate_limit.seconds_until_rate_limit_reset(ACTIONS) == 0.0


def test_close_when_below_threshold_waits_until_reset() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=5, reset_in=30))
    assert rate_limit.is_close_to_rate_limit(ACTIONS) is True
    assert 0 < rate_limit.seconds_until_rate_limit_reset(ACTIONS) <= 30


def test_threshold_is_exclusive() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=ACTIONS_MIN))
    assert rate_limit.is_close_to_rate_limit(ACTIONS) is False
    rate_limit.record_rate_limit_headers(_headers(remaining=ACTIONS_MIN - 1))
    assert rate_limit.is_close_to_rate_limit(ACTIONS) is True


def test_expired_window_lets_the_run_proceed() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=-1))
    assert rate_limit.is_close_to_rate_limit(ACTIONS) is False
    assert rate_limit.seconds_until_rate_limit_reset(ACTIONS) == 0.0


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


def _event(event_type: str) -> MagicMock:
    mock_event = MagicMock()
    mock_event.event_type = event_type
    return mock_event


@pytest.mark.asyncio
async def test_resync_waits_for_the_window_when_close_to_the_limit() -> None:
    rate_limit.record_rate_limit_headers(
        _headers(remaining=RESYNC_MIN - 1, reset_in=30)
    )
    with (
        patch("plain.rate_limit.event", _event(EventType.RESYNC)),
        patch("plain.rate_limit.asyncio.sleep") as sleep,
    ):
        await rate_limit.wait_if_resync_close_to_rate_limit()
    sleep.assert_awaited_once()
    assert sleep.await_args is not None
    assert 0 < sleep.await_args.args[0] <= 30


@pytest.mark.asyncio
async def test_resync_does_not_wait_with_enough_quota() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=RESYNC_MIN, reset_in=30))
    with (
        patch("plain.rate_limit.event", _event(EventType.RESYNC)),
        patch("plain.rate_limit.asyncio.sleep") as sleep,
    ):
        await rate_limit.wait_if_resync_close_to_rate_limit()
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_resync_does_not_wait_after_the_window_reset() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=-1))
    with (
        patch("plain.rate_limit.event", _event(EventType.RESYNC)),
        patch("plain.rate_limit.asyncio.sleep") as sleep,
    ):
        await rate_limit.wait_if_resync_close_to_rate_limit()
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_live_events_never_wait_on_the_threshold() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=30))
    with (
        patch("plain.rate_limit.event", _event(EventType.HTTP_REQUEST)),
        patch("plain.rate_limit.asyncio.sleep") as sleep,
    ):
        await rate_limit.wait_if_resync_close_to_rate_limit()
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_requests_outside_an_event_context_never_wait() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=30))
    mock_event = MagicMock()
    type(mock_event).event_type = PropertyMock(side_effect=EventContextNotFoundError())
    with (
        patch("plain.rate_limit.event", mock_event),
        patch("plain.rate_limit.asyncio.sleep") as sleep,
    ):
        await rate_limit.wait_if_resync_close_to_rate_limit()
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_client_pauses_a_resync_request_but_not_a_live_event_request() -> None:
    client = _client(
        lambda request: httpx.Response(
            200, json={"data": {"ok": {}}}, headers=_headers(remaining=10)
        )
    )
    with patch("plain.rate_limit.asyncio.sleep") as sleep:
        with patch("plain.rate_limit.event", _event(EventType.HTTP_REQUEST)):
            await client.execute("query { ok }")
        sleep.assert_not_awaited()
        with patch("plain.rate_limit.event", _event(EventType.RESYNC)):
            await client.execute("query { ok }")
        sleep.assert_awaited_once()


def test_thresholds_are_a_share_of_the_budget() -> None:
    assert (ACTIONS, RESYNC) == (0.1, 0.2)
    rate_limit.record_rate_limit_headers(_headers(remaining=150, limit=1000))
    assert rate_limit.is_close_to_rate_limit(RESYNC) is True
    assert rate_limit.is_close_to_rate_limit(ACTIONS) is False
    # The same remaining count is plenty on a bigger budget.
    rate_limit.record_rate_limit_headers(_headers(remaining=150, limit=10000))
    assert rate_limit.is_close_to_rate_limit(RESYNC) is True
    rate_limit.record_rate_limit_headers(_headers(remaining=150, limit=500))
    assert rate_limit.is_close_to_rate_limit(RESYNC) is False


def test_zero_fraction_only_counts_an_exhausted_window() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=1))
    assert rate_limit.is_close_to_rate_limit(0.0) is False
    rate_limit.record_rate_limit_headers(_headers(remaining=0))
    assert rate_limit.is_close_to_rate_limit(0.0) is True


def test_actions_and_resync_use_different_thresholds() -> None:
    assert ACTIONS < RESYNC
    # Between the two thresholds a resync request waits but an action still runs.
    rate_limit.record_rate_limit_headers(_headers(remaining=ACTIONS_MIN + 1))
    assert rate_limit.is_close_to_rate_limit(RESYNC) is True
    assert rate_limit.is_close_to_rate_limit(ACTIONS) is False


@pytest.mark.asyncio
async def test_resync_waits_but_an_action_does_not_between_the_thresholds() -> None:
    rate_limit.record_rate_limit_headers(
        _headers(remaining=ACTIONS_MIN + 1, reset_in=30)
    )
    with (
        patch("plain.rate_limit.event", _event(EventType.RESYNC)),
        patch("plain.rate_limit.asyncio.sleep") as sleep,
    ):
        await rate_limit.wait_if_resync_close_to_rate_limit()
    sleep.assert_awaited_once()
    assert rate_limit.seconds_until_rate_limit_reset(ACTIONS) == 0.0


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


def _processor() -> Any:
    from webhook_processors.discussion_webhook_processor import (
        DiscussionWebhookProcessor,
    )

    return DiscussionWebhookProcessor(MagicMock())


def test_live_event_processor_retries_only_rate_limit_errors() -> None:
    processor = _processor()
    assert processor.should_retry(PlainRateLimitError(429, "slow down")) is True
    assert processor.should_retry(PlainHTTPError(500, "boom")) is False


def test_live_event_retry_waits_for_the_rate_limit_window() -> None:
    processor = _processor()
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=40))
    assert 30 < processor.calculate_retry_delay() <= 40


def test_live_event_retry_delay_is_capped_and_defaults_to_backoff() -> None:
    processor = _processor()
    assert processor.calculate_retry_delay() == processor.initial_retry_delay_seconds
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=600))
    assert processor.calculate_retry_delay() == 60.0
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=-1))
    assert processor.calculate_retry_delay() == processor.initial_retry_delay_seconds
