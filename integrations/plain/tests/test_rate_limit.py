import time
from datetime import datetime, timezone
from typing import Any, Iterator
from unittest.mock import MagicMock, PropertyMock, patch

import httpx
import pytest
from port_ocean.context.event import EventType
from port_ocean.exceptions.context import EventContextNotFoundError
from port_ocean.helpers.retry import RetryConfig, RetryTransport

from plain import rate_limit
from plain.constants import (
    RATE_LIMIT_RESERVE_FRACTION_FOR_ACTIONS as ACTIONS,
    RATE_LIMIT_RESERVE_FRACTION_FOR_RESYNC as RESYNC,
    RATE_LIMIT_RESUME_FRACTION_FOR_RESYNC as RESYNC_RESUME,
)
from plain.exceptions import PlainHTTPError, PlainRateLimitError

API_URL = "https://core-api.uk.plain.com/graphql/v1"

# A generic 10% threshold, and with the 1000-request budget used by _headers:
# 10% and the default 20% resync reserve of it.
TEN_PERCENT = 0.1
TEN_PERCENT_MIN = 100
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


def test_headerless_response_does_not_touch_fully_faded_usage() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=500, reset_in=-61))
    rate_limit.record_rate_limit_headers({})
    status = rate_limit.get_rate_limit_status()
    assert status is not None and status.remaining == 500


def test_headerless_response_without_any_status_stays_unknown() -> None:
    rate_limit.record_rate_limit_headers({})
    assert rate_limit.get_rate_limit_status() is None


def test_not_close_without_any_status() -> None:
    assert rate_limit.is_close_to_rate_limit(TEN_PERCENT) is False
    assert rate_limit.seconds_until_quota_recovers(TEN_PERCENT) == 0.0


def test_not_close_with_plenty_remaining() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=500))
    assert rate_limit.is_close_to_rate_limit(TEN_PERCENT) is False
    assert rate_limit.seconds_until_quota_recovers(TEN_PERCENT) == 0.0


def test_close_when_below_threshold_waits_until_the_quota_recovers() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=5, reset_in=30))
    assert rate_limit.is_close_to_rate_limit(TEN_PERCENT) is True
    # Not just until the reset: 995 used must fade to 900 (about 5.7s after it).
    assert 35 < rate_limit.seconds_until_quota_recovers(TEN_PERCENT) <= 40


def test_threshold_is_exclusive() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=TEN_PERCENT_MIN))
    assert rate_limit.is_close_to_rate_limit(TEN_PERCENT) is False
    rate_limit.record_rate_limit_headers(_headers(remaining=TEN_PERCENT_MIN - 1))
    assert rate_limit.is_close_to_rate_limit(TEN_PERCENT) is True


def test_fully_faded_usage_lets_the_run_proceed() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=-61))
    assert rate_limit.is_close_to_rate_limit(TEN_PERCENT) is False
    assert rate_limit.seconds_until_quota_recovers(TEN_PERCENT) == 0.0


def test_reset_time_is_not_recovery() -> None:
    # Plain fades usage over the minute after the reset, so a spent budget is
    # still nearly spent right at the reset.
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=-1))
    assert rate_limit.is_close_to_rate_limit(TEN_PERCENT) is True
    assert 4 < rate_limit.seconds_until_quota_recovers(TEN_PERCENT) < 10


def test_estimated_remaining_follows_the_linear_fade() -> None:
    now = time.time()
    status = rate_limit.RateLimitStatus(limit=1000, remaining=0, reset_at=now)
    assert status.estimated_remaining(now - 5) == 0
    assert status.estimated_remaining(now + 15) == pytest.approx(250)
    assert status.estimated_remaining(now + 30) == pytest.approx(500)
    assert status.estimated_remaining(now + 45) == pytest.approx(750)
    assert status.estimated_remaining(now + 60) == 1000
    assert status.estimated_remaining(now + 600) == 1000


def test_resume_fraction() -> None:
    assert RESYNC_RESUME == 0.7


def test_resync_waits_until_70_percent_is_back() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=10))
    # Reset (10s) + 70% of the 60s fade (42s) + the 1s margin.
    wait = rate_limit.seconds_until_quota_recovers(RESYNC, RESYNC_RESUME)
    assert 52.5 < wait <= 53.5


def test_actions_wait_only_until_the_budget_is_no_longer_empty() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=10))
    # Reset (10s) + the first request fading back (~0.06s) + the 1s margin.
    wait = rate_limit.seconds_until_quota_recovers(ACTIONS)
    assert 10.5 < wait <= 11.5


def test_waiting_only_starts_below_the_trigger_not_the_resume_level() -> None:
    # 250 left is below 70% but above the 20% trigger: no wait at all.
    rate_limit.record_rate_limit_headers(_headers(remaining=250, reset_in=30))
    assert rate_limit.is_close_to_rate_limit(RESYNC) is False
    assert rate_limit.seconds_until_quota_recovers(RESYNC, RESYNC_RESUME) == 0.0


def test_after_waiting_the_run_is_no_longer_close() -> None:
    # Once the resume level is reached the trigger no longer fires.
    now = time.time()
    status = rate_limit.RateLimitStatus(limit=1000, remaining=0, reset_at=now - 43)
    rate_limit._latest = status
    assert status.estimated_remaining() >= 700
    assert rate_limit.is_close_to_rate_limit(RESYNC) is False


def test_wait_matches_plains_own_example() -> None:
    # Plain: after using all 1000 in one minute, about 500 are back halfway
    # through the next minute, i.e. 30s after the reset.
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=10))
    assert rate_limit.is_close_to_rate_limit(0.5) is True
    wait = rate_limit.seconds_until_quota_recovers(0.5)
    assert 10 + 30 < wait <= 10 + 30 + 2  # reset + half the fade + margin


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
    # The same transport chain as production (rate limiter on every attempt),
    # without retries so a 429 surfaces at once.
    client._http_client = httpx.AsyncClient(
        transport=RetryTransport(
            wrapped_transport=httpx.MockTransport(handler),
            retry_config=RetryConfig(max_attempts=0, rate_limiter=client.rate_limiter),
        )
    )
    return client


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
    # 199 left: 700 (70%) are back about 37s after the reset, plus the margin.
    assert 65 <= sleep.await_args.args[0] <= 72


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
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=-61))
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
    assert (ACTIONS, RESYNC) == (0.0, 0.2)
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
    # Below the resync reserve a resync request waits but an action still runs;
    # actions wait only for an exhausted budget.
    rate_limit.record_rate_limit_headers(_headers(remaining=1))
    assert rate_limit.is_close_to_rate_limit(RESYNC) is True
    assert rate_limit.is_close_to_rate_limit(ACTIONS) is False
    rate_limit.record_rate_limit_headers(_headers(remaining=0))
    assert rate_limit.is_close_to_rate_limit(ACTIONS) is True


@pytest.mark.asyncio
async def test_resync_waits_but_an_action_does_not_below_the_reserve() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=1, reset_in=30))
    with (
        patch("plain.rate_limit.event", _event(EventType.RESYNC)),
        patch("plain.rate_limit.asyncio.sleep") as sleep,
    ):
        await rate_limit.wait_if_resync_close_to_rate_limit()
    sleep.assert_awaited_once()
    assert rate_limit.seconds_until_quota_recovers(ACTIONS) == 0.0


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


def test_live_event_retry_waits_for_the_quota_without_a_retry_after() -> None:
    processor = _processor()
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=40))
    assert 40 < processor.calculate_retry_delay() <= 45


@pytest.mark.asyncio
async def test_live_event_retry_uses_plains_retry_after() -> None:
    processor = _processor()
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=40))
    await processor.on_error(PlainRateLimitError(429, "slow", retry_after=7))
    assert processor.calculate_retry_delay() == 8.0  # retry-after + 1s margin
    await processor.on_error(PlainHTTPError(500, "boom"))
    assert processor.calculate_retry_delay() > 40  # back to the estimate


@pytest.mark.asyncio
async def test_live_event_retry_after_is_capped() -> None:
    processor = _processor()
    await processor.on_error(PlainRateLimitError(429, "slow", retry_after=500))
    assert processor.calculate_retry_delay() == 60.0


def test_parse_retry_after() -> None:
    assert rate_limit.parse_retry_after({"retry-after": "12"}) == 12.0
    assert rate_limit.parse_retry_after({"retry-after": "1.5"}) == 1.5
    assert rate_limit.parse_retry_after({}) is None
    assert rate_limit.parse_retry_after({"retry-after": "soon"}) is None
    assert rate_limit.parse_retry_after({"retry-after": "-3"}) is None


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


def test_live_event_retry_delay_is_capped_and_defaults_to_backoff() -> None:
    processor = _processor()
    assert processor.calculate_retry_delay() == processor.initial_retry_delay_seconds
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=600))
    assert processor.calculate_retry_delay() == 60.0
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=-61))
    assert processor.calculate_retry_delay() == processor.initial_retry_delay_seconds


def _config(**values: Any) -> Any:
    mock_ocean = MagicMock()
    mock_ocean.integration_config = values
    return patch("plain.rate_limit.ocean", mock_ocean)


@pytest.fixture(autouse=True)
def _clean_reserve_warnings() -> Iterator[None]:
    rate_limit._warned_invalid_reserve.clear()
    yield
    rate_limit._warned_invalid_reserve.clear()


def test_resync_reserve_defaults_to_20_percent() -> None:
    with _config():
        assert rate_limit.resync_reserve_fraction() == RESYNC == 0.2
    with _config(resync_rate_limit_reserve_percent=None):
        assert rate_limit.resync_reserve_fraction() == 0.2
    with _config(resync_rate_limit_reserve_percent=""):
        assert rate_limit.resync_reserve_fraction() == 0.2


def test_resync_reserve_defaults_without_an_ocean_context() -> None:
    from port_ocean.exceptions.context import PortOceanContextNotFoundError

    class _NoContext:
        @property
        def integration_config(self) -> Any:
            raise PortOceanContextNotFoundError("no ocean")

    with patch("plain.rate_limit.ocean", _NoContext()):
        assert rate_limit.resync_reserve_fraction() == 0.2


@pytest.mark.parametrize(
    ("configured", "expected"),
    [(50, 0.5), ("50", 0.5), (0, 0.0), (1, 0.01), (90, 0.9), (" 35 ", 0.35)],
)
def test_resync_reserve_reads_the_configured_percent(
    configured: Any, expected: float
) -> None:
    with _config(resync_rate_limit_reserve_percent=configured):
        assert rate_limit.resync_reserve_fraction() == pytest.approx(expected)


@pytest.mark.parametrize("configured", [-1, 91, 100, "abc", "12.5", 12.5, True])
def test_resync_reserve_falls_back_to_the_default_when_invalid(
    configured: Any,
) -> None:
    with _config(resync_rate_limit_reserve_percent=configured):
        assert rate_limit.resync_reserve_fraction() == 0.2


def test_invalid_resync_reserve_warns_once_per_value() -> None:
    with (
        _config(resync_rate_limit_reserve_percent=150),
        patch("plain.rate_limit.logger") as logger,
    ):
        rate_limit.resync_reserve_fraction()
        rate_limit.resync_reserve_fraction()
    assert logger.warning.call_count == 1


def test_resync_resume_is_never_below_the_trigger() -> None:
    assert rate_limit.resync_resume_fraction(0.2) == RESYNC_RESUME == 0.7
    assert rate_limit.resync_resume_fraction(0.5) == 0.7
    assert rate_limit.resync_resume_fraction(0.8) == 0.8


@pytest.mark.asyncio
async def test_resync_uses_the_configured_reserve() -> None:
    # 400 of 1000 left: fine at the default 20%, but below a 50% reserve.
    rate_limit.record_rate_limit_headers(_headers(remaining=400, reset_in=30))
    with (
        patch("plain.rate_limit.event", _event(EventType.RESYNC)),
        patch("plain.rate_limit.asyncio.sleep") as sleep,
    ):
        with _config():
            await rate_limit.wait_if_resync_close_to_rate_limit()
        sleep.assert_not_awaited()
        with _config(resync_rate_limit_reserve_percent=50):
            await rate_limit.wait_if_resync_close_to_rate_limit()
    sleep.assert_awaited_once()
    assert sleep.await_args is not None
    assert sleep.await_args.args[0] > 30


@pytest.mark.asyncio
async def test_a_reserve_of_zero_only_waits_when_the_budget_is_exhausted() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=5, reset_in=30))
    with (
        patch("plain.rate_limit.event", _event(EventType.RESYNC)),
        patch("plain.rate_limit.asyncio.sleep") as sleep,
        _config(resync_rate_limit_reserve_percent=0),
    ):
        await rate_limit.wait_if_resync_close_to_rate_limit()
    sleep.assert_not_awaited()
