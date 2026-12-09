import asyncio
import time
from contextlib import ExitStack
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from port_ocean.context.event import EventType
from port_ocean.helpers.retry import RetryConfig, RetryTransport
from port_ocean.rate_limiting.centralized_rate_limiter import CentralizedRateLimiter
from port_ocean.rate_limiting.models import RateLimitAcquireDecision, SyncTier
from port_ocean.rate_limiting.pool_state_utils import (
    pool_state_from_redis_hash,
    record_hash_mapping,
)

from plain import rate_limit
from plain.constants import RATE_LIMIT_POOL
from plain.exceptions import PlainHTTPError, PlainRateLimitError
from plain.rate_limit_wrapper import PlainRateLimitWrapper, published_limit

API_URL = "https://core-api.uk.plain.com/graphql/v1"
WRAPPER_OCEAN = "port_ocean.rate_limiting.rate_limit_wrapper.ocean"


@pytest.fixture(autouse=True)
def _clean_status() -> Iterator[None]:
    rate_limit.reset_rate_limit_status()
    rate_limit._warned_invalid_reserve.clear()
    yield
    rate_limit.reset_rate_limit_status()
    rate_limit._warned_invalid_reserve.clear()


def _headers(
    remaining: int | None = 900, limit: int | None = 1000, reset_in: float = 30.0
) -> dict[str, str]:
    headers: dict[str, str] = {}
    if limit is not None:
        headers["x-ratelimit-limit"] = str(limit)
    if remaining is not None:
        headers["x-ratelimit-remaining"] = str(remaining)
    reset_at = datetime.fromtimestamp(time.time() + reset_in, tz=timezone.utc)
    headers["x-ratelimit-reset"] = reset_at.isoformat(timespec="milliseconds").replace(
        "+00:00", "Z"
    )
    return headers


def _response(status_code: int = 200, headers: dict[str, str] | None = None) -> Any:
    return httpx.Response(status_code, headers=headers or {})


def _reserve(percent: int | None) -> Any:
    mock_ocean = MagicMock()
    mock_ocean.integration_config = (
        {} if percent is None else {"resync_rate_limit_reserve_percent": percent}
    )
    return patch("plain.rate_limit.ocean", mock_ocean)


def _redis_on() -> Any:
    return patch(WRAPPER_OCEAN, SimpleNamespace(centralized_rate_limiter=object()))


def _redis_off() -> Any:
    return patch(WRAPPER_OCEAN, SimpleNamespace(centralized_rate_limiter=None))


# Publishing Plain's headers


def test_uses_the_graphql_pool() -> None:
    assert PlainRateLimitWrapper().pool == RATE_LIMIT_POOL == "graphql"


def test_publishes_remaining_and_reset_as_reported() -> None:
    with _reserve(None):
        state = PlainRateLimitWrapper()._parse_centralized_state(
            _response(headers=_headers(remaining=900, reset_in=30)), context=""
        )
    assert state is not None
    assert state.remaining == 900
    assert state.reset_at is not None
    assert 25 < state.reset_at - time.time() <= 30
    assert state.blocked_until is None


@pytest.mark.parametrize(
    ("percent", "expected"),
    [(None, 800), (20, 800), (50, 2000), (90, 3600), (10, 400), (0, 1)],
)
def test_published_limit_follows_the_configured_reserve(
    percent: int | None, expected: int
) -> None:
    with _reserve(percent):
        state = PlainRateLimitWrapper()._parse_centralized_state(
            _response(headers=_headers(limit=1000)), context=""
        )
    assert state is not None and state.limit == expected


def test_an_invalid_reserve_falls_back_to_the_default() -> None:
    with _reserve(500):
        state = PlainRateLimitWrapper()._parse_centralized_state(
            _response(headers=_headers(limit=1000)), context=""
        )
    assert state is not None and state.limit == 800


def test_published_limit_is_never_zero() -> None:
    assert published_limit(1000, 0.0) == 1
    assert published_limit(3, 0.01) == 1


def test_missing_or_malformed_headers_are_not_published() -> None:
    wrapper = PlainRateLimitWrapper()
    assert wrapper._parse_centralized_state(_response(), context="") is None
    assert (
        wrapper._parse_centralized_state(
            _response(headers=_headers(remaining=None)), context=""
        )
        is None
    )
    malformed = {**_headers(), "x-ratelimit-limit": "lots"}
    assert (
        wrapper._parse_centralized_state(_response(headers=malformed), context="")
        is None
    )


def test_429_blocks_the_pool_until_retry_after() -> None:
    now = 1_000_000.0
    headers = {**_headers(remaining=0), "retry-after": "12"}
    with patch("plain.rate_limit_wrapper.time.time", return_value=now), _reserve(None):
        state = PlainRateLimitWrapper()._parse_centralized_state(
            _response(429, headers), context=""
        )
    assert state is not None
    assert state.remaining == 0
    assert state.blocked_until == now + 12


def test_429_without_retry_after_blocks_until_plains_reset() -> None:
    wrapper = PlainRateLimitWrapper()
    with _reserve(None):
        state = wrapper._parse_centralized_state(
            _response(429, _headers(remaining=0, reset_in=30)), context=""
        )
    assert state is not None and state.reset_at is not None
    # Usage starts fading at the reset, so the pool reopens just after it.
    assert state.blocked_until == state.reset_at + 1.0
    assert wrapper._centralized_is_rate_limited(_response(429)) is True
    assert wrapper._centralized_is_rate_limited(_response(500)) is False


def test_429_with_a_past_reset_uses_oceans_default_block() -> None:
    with _reserve(None):
        state = PlainRateLimitWrapper()._parse_centralized_state(
            _response(429, _headers(remaining=0, reset_in=-5)), context=""
        )
    assert state is not None and state.blocked_until is None


def test_429_without_any_timing_uses_oceans_default_block() -> None:
    state = PlainRateLimitWrapper()._parse_centralized_state(_response(429), context="")
    assert state is not None and state.blocked_until is None


def test_retry_after_wins_over_the_reset_time() -> None:
    now = 1_000_000.0
    headers = {**_headers(remaining=0, reset_in=30), "retry-after": "3"}
    with patch("plain.rate_limit_wrapper.time.time", return_value=now), _reserve(None):
        state = PlainRateLimitWrapper()._parse_centralized_state(
            _response(429, headers), context=""
        )
    assert state is not None and state.blocked_until == now + 3


def test_429_without_quota_headers_still_blocks_every_pod() -> None:
    now = 1_000_000.0
    with patch("plain.rate_limit_wrapper.time.time", return_value=now):
        state = PlainRateLimitWrapper()._parse_centralized_state(
            _response(429, {"retry-after": "5"}), context=""
        )
    assert state is not None
    assert (state.remaining, state.limit, state.reset_at) == (None, None, None)
    assert state.blocked_until == now + 5


# The reserve against Ocean's own centralized admission rules


def _admission(remaining: int, percent: int | None, tier: SyncTier) -> Any:
    with _reserve(percent):
        state = PlainRateLimitWrapper()._parse_centralized_state(
            _response(headers=_headers(remaining=remaining, limit=1000)), context=""
        )
    assert state is not None
    now = time.time()
    pool = pool_state_from_redis_hash(
        record_hash_mapping(state, is_rate_limited=False, now=now)
    )
    limiter = CentralizedRateLimiter("org", MagicMock(), MagicMock())
    return limiter._admission_from_pool(pool, tier, now)


def _backs_off(remaining: int, percent: int | None, tier: SyncTier) -> bool:
    result = _admission(remaining, percent, tier)
    return result is not None and result.decision == RateLimitAcquireDecision.BLOCK


@pytest.mark.parametrize(
    ("percent", "reserve_requests"),
    [(None, 200), (20, 200), (10, 100), (50, 500), (90, 900)],
)
def test_full_resync_backs_off_at_the_configured_reserve(
    percent: int | None, reserve_requests: int
) -> None:
    assert _backs_off(reserve_requests + 1, percent, SyncTier.LOW) is False
    assert _backs_off(reserve_requests, percent, SyncTier.LOW) is True
    assert _backs_off(reserve_requests - 1, percent, SyncTier.LOW) is True


def test_a_reserve_of_zero_only_backs_off_on_an_exhausted_budget() -> None:
    assert _backs_off(1, 0, SyncTier.LOW) is False
    assert _backs_off(0, 0, SyncTier.LOW) is True


@pytest.mark.parametrize("percent", [None, 0, 50, 90])
def test_live_events_and_actions_never_wait_on_the_reserve(
    percent: int | None,
) -> None:
    assert _backs_off(1, percent, SyncTier.HIGH) is False
    assert _backs_off(0, percent, SyncTier.HIGH) is True


# Redis mode vs local mode


def test_redis_mode_executor_hooks_never_pause() -> None:
    rate_limit._latest = rate_limit.RateLimitStatus(
        limit=1000, remaining=0, reset_at=time.time() + 30
    )
    wrapper = PlainRateLimitWrapper()
    with _redis_on():
        assert wrapper.is_close_to_rate_limit() is False
        assert wrapper.seconds_until_rate_limit_reset() == 0.0
    with _redis_off():
        assert wrapper.is_close_to_rate_limit() is True
        assert 30 < wrapper.seconds_until_rate_limit_reset() <= 32


@pytest.mark.asyncio
async def test_redis_mode_publishes_the_scaled_state_and_skips_the_local_tracker() -> (
    None
):
    record = AsyncMock()
    with (
        _redis_on(),
        _reserve(50),
        patch(
            "port_ocean.rate_limiting.rate_limit_wrapper.record_centralized_rate_limit",
            record,
        ),
    ):
        await PlainRateLimitWrapper().record_rate_limit_response(
            _response(headers=_headers(remaining=600, limit=1000))
        )
    record.assert_awaited_once()
    assert record.await_args is not None
    pool, state = record.await_args.args
    assert pool == "graphql"
    assert (state.remaining, state.limit) == (600, 2000)
    assert record.await_args.kwargs == {"is_rate_limited": False}
    assert rate_limit.get_rate_limit_status() is None


@pytest.mark.asyncio
async def test_redis_mode_acquire_waits_on_the_shared_pool() -> None:
    wait = AsyncMock()
    with (
        _redis_on(),
        patch(
            "port_ocean.rate_limiting.rate_limit_wrapper.await_centralized_rate_limit",
            wait,
        ),
        patch("plain.rate_limit.asyncio.sleep") as local_sleep,
    ):
        wrapper = PlainRateLimitWrapper()
        async with wrapper:
            await wrapper.acquire()
    wait.assert_awaited_once_with("graphql")
    local_sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_local_mode_records_headers_and_paces_resync() -> None:
    wrapper = PlainRateLimitWrapper()
    resync = MagicMock()
    resync.event_type = EventType.RESYNC
    with (
        _redis_off(),
        _reserve(None),
        patch("plain.rate_limit.event", resync),
        patch("plain.rate_limit.asyncio.sleep") as sleep,
    ):
        await wrapper.record_rate_limit_response(
            _response(headers=_headers(remaining=150, limit=1000))
        )
        status = rate_limit.get_rate_limit_status()
        assert status is not None and status.remaining == 150
        async with wrapper:
            pass
    sleep.assert_awaited_once()


@pytest.mark.asyncio
async def test_local_mode_uses_the_configured_reserve() -> None:
    wrapper = PlainRateLimitWrapper()
    resync = MagicMock()
    resync.event_type = EventType.RESYNC
    rate_limit.record_rate_limit_headers(_headers(remaining=400, limit=1000))
    with (
        _redis_off(),
        patch("plain.rate_limit.event", resync),
        patch("plain.rate_limit.asyncio.sleep") as sleep,
    ):
        with _reserve(20):
            async with wrapper:
                pass
        sleep.assert_not_awaited()
        with _reserve(50):
            async with wrapper:
                pass
    sleep.assert_awaited_once()


# Client wiring


def _client(handler: Any, retry_config: RetryConfig | None = None) -> Any:
    mock_ocean = MagicMock()
    mock_ocean.integration_config = {
        "api_token": "plainApiKey_test",
        "api_url": API_URL,
    }
    mock_ocean.config.integration.identifier = "plain"
    with patch("plain.client.ocean", mock_ocean):
        from plain.client import PlainClient

        client = PlainClient(http_client=httpx.AsyncClient())
    config = retry_config or RetryConfig(rate_limiter=client.rate_limiter)
    config.rate_limiter = client.rate_limiter
    client._http_client = httpx.AsyncClient(
        transport=RetryTransport(
            wrapped_transport=httpx.MockTransport(handler), retry_config=config
        )
    )
    return client


def test_client_wires_the_wrapper_into_its_retry_transport() -> None:
    mock_ocean = MagicMock()
    mock_ocean.integration_config = {
        "api_token": "plainApiKey_test",
        "api_url": API_URL,
    }
    mock_ocean.config.integration.identifier = "plain"
    mock_ocean.config.client_timeout = 30
    with (
        patch("plain.client.ocean", mock_ocean),
        patch("plain.client.OceanAsyncClient") as async_client,
    ):
        from plain.client import PlainClient

        client = PlainClient()
    retry_config = async_client.call_args.kwargs["retry_config"]
    assert isinstance(client.rate_limiter, PlainRateLimitWrapper)
    assert retry_config.rate_limiter is client.rate_limiter


@pytest.mark.asyncio
async def test_a_query_hitting_a_429_is_retried_by_the_transport() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429, text="slow down", headers={"retry-after": "1"})
        return httpx.Response(200, json={"data": {"ok": {}}}, headers=_headers())

    client = _client(handler)
    with _redis_off(), patch("port_ocean.helpers.retry.asyncio.sleep", new=AsyncMock()):
        assert await client.execute("query { ok }") == {"ok": {}}
    assert len(calls) == 2
    status = rate_limit.get_rate_limit_status()
    assert status is not None and status.remaining == 900


# Requests the retry transport does not retry (mutations, probes) still go
# through the rate limiter, exactly once.

SHARED = "port_ocean.rate_limiting.rate_limit_wrapper"
MUTATION_OK = {"data": {"m": {"ok": True}}}


def _shared_pool() -> tuple[AsyncMock, AsyncMock, Any]:
    wait, record = AsyncMock(), AsyncMock()
    patches = (
        _redis_on(),
        patch(f"{SHARED}.await_centralized_rate_limit", wait),
        patch(f"{SHARED}.record_centralized_rate_limit", record),
    )
    return wait, record, patches


async def _mutate(client: Any) -> Any:
    return await client.execute_mutation(
        "mutation M { m { ok error { message } } }", {}, "M", "m"
    )


@pytest.mark.asyncio
async def test_redis_mode_mutation_waits_on_and_records_the_pool_once() -> None:
    client = _client(
        lambda request: httpx.Response(200, json=MUTATION_OK, headers=_headers())
    )
    wait, record, (redis, waits, records) = _shared_pool()
    with redis, waits, records, _reserve(None):
        await _mutate(client)
    wait.assert_awaited_once_with("graphql")
    record.assert_awaited_once()
    assert record.await_args is not None
    assert record.await_args.kwargs == {"is_rate_limited": False}


@pytest.mark.asyncio
async def test_local_mode_mutation_updates_the_local_status() -> None:
    client = _client(
        lambda request: httpx.Response(
            200, json=MUTATION_OK, headers=_headers(remaining=321)
        )
    )
    with _redis_off():
        await _mutate(client)
    status = rate_limit.get_rate_limit_status()
    assert status is not None and status.remaining == 321


@pytest.mark.asyncio
async def test_a_probe_waits_on_and_records_the_pool_once() -> None:
    client = _client(
        lambda request: httpx.Response(
            200, json={"data": {"ok": {}}}, headers=_headers()
        )
    )
    wait, record, (redis, waits, records) = _shared_pool()
    with redis, waits, records, _reserve(None):
        await client.execute("query { ok }", skip_retry=True)
    wait.assert_awaited_once()
    record.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_retryable_query_is_not_counted_twice() -> None:
    client = _client(
        lambda request: httpx.Response(
            200, json={"data": {"ok": {}}}, headers=_headers()
        )
    )
    wait, record, (redis, waits, records) = _shared_pool()
    with redis, waits, records, _reserve(None):
        await client.execute("query { ok }")
    wait.assert_awaited_once()
    record.assert_awaited_once()


@pytest.mark.asyncio
async def test_local_mode_headerless_mutation_counts_one_request() -> None:
    rate_limit.record_rate_limit_headers(_headers(remaining=500))
    client = _client(lambda request: httpx.Response(200, json=MUTATION_OK))
    with _redis_off():
        await _mutate(client)
    status = rate_limit.get_rate_limit_status()
    assert status is not None and status.remaining == 499


# A mutation that gets a 429 is resent after waiting; nothing else is resent.

CLIENT_SLEEP = "plain.client.asyncio.sleep"
SLOW_DOWN = {"retry-after": "7"}


def _sequence(*responses: httpx.Response) -> tuple[list[httpx.Request], Any]:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return responses[min(len(calls), len(responses)) - 1]

    return calls, handler


def _mode(redis_on: bool) -> ExitStack:
    """Redis on (shared pool waits and records mocked) or the local limiter."""
    stack = ExitStack()
    stack.enter_context(_reserve(None))
    if redis_on:
        _, _, patches = _shared_pool()
        for context in patches:
            stack.enter_context(context)
    else:
        stack.enter_context(_redis_off())
    return stack


def _429(headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(429, text="slow down", headers=headers or {})


def _ok() -> httpx.Response:
    return httpx.Response(200, json=MUTATION_OK, headers=_headers(remaining=500))


@pytest.mark.asyncio
async def test_local_mode_mutation_429_is_resent_after_retry_after() -> None:
    calls, handler = _sequence(_429({**_headers(remaining=0), **SLOW_DOWN}), _ok())
    client = _client(handler)
    with _redis_off(), patch(CLIENT_SLEEP, new=AsyncMock()) as sleep:
        result = await _mutate(client)
    assert result == {"ok": True}
    assert len(calls) == 2
    sleep.assert_awaited_once_with(8.0)  # retry-after + 1s margin
    status = rate_limit.get_rate_limit_status()
    assert status is not None and status.remaining == 500


@pytest.mark.asyncio
async def test_redis_mode_mutation_429_blocks_the_pool_and_is_resent() -> None:
    now = 1_000_000.0
    calls, handler = _sequence(_429({**_headers(remaining=0), **SLOW_DOWN}), _ok())
    client = _client(handler)
    wait, record, (redis, waits, records) = _shared_pool()
    with (
        redis,
        waits,
        records,
        _reserve(None),
        patch("plain.rate_limit_wrapper.time.time", return_value=now),
        patch(CLIENT_SLEEP, new=AsyncMock()) as sleep,
    ):
        assert await _mutate(client) == {"ok": True}
    assert len(calls) == 2
    sleep.assert_awaited_once_with(8.0)
    # Every attempt waits on and records the shared pool.
    assert wait.await_count == 2
    assert record.await_count == 2
    first, second = record.await_args_list
    pool, state = first.args
    assert pool == "graphql"
    assert first.kwargs == {"is_rate_limited": True}
    assert state.blocked_until == now + 7
    assert second.kwargs == {"is_rate_limited": False}


@pytest.mark.asyncio
@pytest.mark.parametrize("redis_on", [False, True])
async def test_repeated_mutation_429s_stop_at_the_cap(redis_on: bool) -> None:
    from plain.constants import MUTATION_RATE_LIMIT_MAX_RETRIES

    calls, handler = _sequence(_429({**_headers(remaining=0), **SLOW_DOWN}))
    client = _client(handler)
    with _mode(redis_on), patch(CLIENT_SLEEP, new=AsyncMock()) as sleep:
        with pytest.raises(PlainRateLimitError) as caught:
            await _mutate(client)
    assert MUTATION_RATE_LIMIT_MAX_RETRIES == 3
    assert len(calls) == 1 + MUTATION_RATE_LIMIT_MAX_RETRIES
    assert sleep.await_count == MUTATION_RATE_LIMIT_MAX_RETRIES
    assert caught.value.retry_after == 7.0
    if not redis_on:
        status = rate_limit.get_rate_limit_status()
        assert status is not None and status.remaining == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("redis_on", [False, True])
async def test_a_mutation_5xx_is_never_resent(redis_on: bool) -> None:
    calls, handler = _sequence(httpx.Response(500, text="boom"), _ok())
    client = _client(handler)
    with _mode(redis_on), patch(CLIENT_SLEEP, new=AsyncMock()) as sleep:
        with pytest.raises(PlainHTTPError) as caught:
            await _mutate(client)
    assert not isinstance(caught.value, PlainRateLimitError)
    assert len(calls) == 1
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_mutation_timeout_is_never_resent() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        raise httpx.ReadTimeout("timed out", request=request)

    client = _client(handler)
    with (
        _redis_off(),
        patch(CLIENT_SLEEP, new=AsyncMock()) as sleep,
        pytest.raises(httpx.ReadTimeout),
    ):
        await _mutate(client)
    assert len(calls) == 1
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_probe_429_is_not_resent() -> None:
    calls, handler = _sequence(_429(SLOW_DOWN), _ok())
    client = _client(handler)
    with (
        _redis_off(),
        patch(CLIENT_SLEEP, new=AsyncMock()) as sleep,
        pytest.raises(PlainRateLimitError),
    ):
        await client.execute("query { ok }", skip_retry=True)
    assert len(calls) == 1
    sleep.assert_not_awaited()


def test_mutation_retry_wait_uses_the_quota_estimate_without_retry_after() -> None:
    from plain.client import _mutation_retry_wait

    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=10))
    # Until the reset, plus the first request fading back and the margin.
    assert 10.5 < _mutation_retry_wait(_429(), retry=1) <= 11.5


def test_mutation_retry_wait_falls_back_to_a_doubling_wait() -> None:
    from plain.client import _mutation_retry_wait

    assert [_mutation_retry_wait(_429(), retry) for retry in (1, 2, 3)] == [
        2.0,
        4.0,
        8.0,
    ]


def test_mutation_retry_wait_is_capped() -> None:
    from plain.client import _mutation_retry_wait

    assert _mutation_retry_wait(_429({"retry-after": "500"}), retry=1) == 60.0
    rate_limit.record_rate_limit_headers(_headers(remaining=0, reset_in=600))
    assert _mutation_retry_wait(_429(), retry=1) == 60.0


def test_mutation_retry_wait_uses_the_429s_own_quota_headers() -> None:
    from plain.client import _mutation_retry_wait

    # Nothing tracked locally (as with the centralized limiter): the 429's
    # headers still give the wait until Plain's reset gives a request back.
    assert rate_limit.get_rate_limit_status() is None
    response = _429(_headers(remaining=0, reset_in=10))
    assert 10.5 < _mutation_retry_wait(response, retry=1) <= 11.5


@pytest.mark.asyncio
async def test_redis_mode_mutation_429_without_retry_after_waits_for_the_reset() -> (
    None
):
    calls, handler = _sequence(_429(_headers(remaining=0, reset_in=10)), _ok())
    client = _client(handler)
    wait, record, (redis, waits, records) = _shared_pool()
    with (
        redis,
        waits,
        records,
        _reserve(None),
        patch(CLIENT_SLEEP, new=AsyncMock()) as sleep,
    ):
        assert await _mutate(client) == {"ok": True}
    assert len(calls) == 2
    assert sleep.await_args is not None
    assert 10.5 < sleep.await_args.args[0] <= 11.5
    first = record.await_args_list[0]
    _, state = first.args
    assert first.kwargs == {"is_rate_limited": True}
    assert state.blocked_until == state.reset_at + 1.0


@pytest.mark.asyncio
async def test_each_resend_is_reported_to_the_run_listener() -> None:
    from plain.client import MutationRetryReporter, mutation_retry_listener

    calls, handler = _sequence(_429(SLOW_DOWN), _429(SLOW_DOWN), _ok())
    client = _client(handler)
    reported = AsyncMock()
    reporter = MutationRetryReporter(reported)
    token = mutation_retry_listener.set(reporter)
    try:
        with _redis_off(), patch(CLIENT_SLEEP, new=AsyncMock()):
            await _mutate(client)
        # Reports run in the background; the run drains them.
        await reporter.drain()
    finally:
        mutation_retry_listener.reset(token)
    assert len(calls) == 3
    assert [call.args for call in reported.await_args_list] == [
        (8.0, 1, 3),
        (8.0, 2, 3),
    ]
    assert not reporter.pending


@pytest.mark.asyncio
async def test_a_failing_run_listener_does_not_fail_the_mutation() -> None:
    from plain.client import MutationRetryReporter, mutation_retry_listener

    calls, handler = _sequence(_429(SLOW_DOWN), _ok())
    client = _client(handler)
    reporter = MutationRetryReporter(AsyncMock(side_effect=RuntimeError("down")))
    token = mutation_retry_listener.set(reporter)
    try:
        with (
            _redis_off(),
            patch(CLIENT_SLEEP, new=AsyncMock()),
            patch("plain.client.logger") as logger,
        ):
            assert await _mutate(client) == {"ok": True}
            tasks = set(reporter.pending)
            # The background report fails quietly.
            await reporter.drain()
    finally:
        mutation_retry_listener.reset(token)
    assert len(calls) == 2
    # The failure is logged, and the report task itself ends cleanly.
    assert any(
        call.args[0] == "Could not report the mutation retry: {}"
        and str(call.args[1]) == "down"
        for call in logger.warning.call_args_list
    )
    assert tasks and all(t.done() and t.exception() is None for t in tasks)


def test_pool_block_is_capped_at_one_window() -> None:
    now = 1_000_000.0
    huge_retry_after = {**_headers(remaining=0), "retry-after": "500"}
    far_reset = _headers(remaining=0, reset_in=600)
    with patch("plain.rate_limit_wrapper.time.time", return_value=now), _reserve(None):
        wrapper = PlainRateLimitWrapper()
        by_retry_after = wrapper._parse_centralized_state(
            _response(429, huge_retry_after), context=""
        )
    with _reserve(None):
        before = time.time()
        by_reset = PlainRateLimitWrapper()._parse_centralized_state(
            _response(429, far_reset), context=""
        )
    assert by_retry_after is not None and by_retry_after.blocked_until == now + 60.0
    assert by_reset is not None and by_reset.blocked_until is not None
    assert before + 60 <= by_reset.blocked_until <= time.time() + 60.0


def test_mutation_retry_wait_never_drops_below_the_doubling_fallback() -> None:
    from plain.client import _mutation_retry_wait

    # A reset already in the past: the headers alone would allow a near-instant
    # resend.
    past = _429(_headers(remaining=0, reset_in=-120))
    assert [_mutation_retry_wait(past, retry) for retry in (1, 2, 3)] == [
        2.0,
        4.0,
        8.0,
    ]
    # Quota still left on a 429 (the headers say a request is available now).
    remaining = _429(_headers(remaining=50, reset_in=30))
    assert _mutation_retry_wait(remaining, retry=2) == 4.0


@pytest.mark.asyncio
async def test_a_slow_run_log_does_not_delay_the_resend() -> None:
    from plain.client import MutationRetryReporter, mutation_retry_listener

    calls, handler = _sequence(_429(SLOW_DOWN), _ok())
    client = _client(handler)
    release_listener = asyncio.Event()
    listener_started = asyncio.Event()
    listener_finished = asyncio.Event()
    reported: list[tuple[float, int, int]] = []

    async def slow_listener(wait: float, retry: int, max_retries: int) -> None:
        # Outlasts the (instant, patched) wait: finishes only when released.
        listener_started.set()
        reported.append((wait, retry, max_retries))
        await release_listener.wait()
        listener_finished.set()

    reporter = MutationRetryReporter(slow_listener)

    async def sleep(wait: float) -> None:
        # The report is already started when the wait begins.
        assert reporter.pending

    token = mutation_retry_listener.set(reporter)
    try:
        with (
            _redis_off(),
            patch(CLIENT_SLEEP, new=AsyncMock(side_effect=sleep)) as slept,
        ):
            result = await asyncio.wait_for(_mutate(client), timeout=5)
            # The resend already happened while the listener is still running.
            assert result == {"ok": True}
            assert len(calls) == 2
            await asyncio.wait_for(listener_started.wait(), timeout=5)
            assert not listener_finished.is_set()
            assert len(reporter.pending) == 1
    finally:
        mutation_retry_listener.reset(token)
        release_listener.set()
    slept.assert_awaited_once()
    await asyncio.wait_for(reporter.drain(), timeout=5)
    # The report finished (it ran in the run's context) and was released.
    assert listener_finished.is_set()
    assert reported == [(8.0, 1, 3)]
    assert not reporter.pending


@pytest.mark.asyncio
async def test_resend_reports_reach_the_run_in_order() -> None:
    from plain.client import MutationRetryReporter

    sent: list[int] = []

    async def listener(wait: float, retry: int, max_retries: int) -> None:
        # The first report is the slowest; it must still land first.
        await asyncio.sleep(0.05 if retry == 1 else 0)
        sent.append(retry)

    reporter = MutationRetryReporter(listener)
    for retry in (1, 2, 3):
        reporter.report(8.0, retry)
    await reporter.drain()
    assert sent == [1, 2, 3]


@pytest.mark.asyncio
async def test_a_cancelled_report_does_not_stop_the_next_one() -> None:
    from plain.client import MutationRetryReporter

    hung = asyncio.Event()
    sent: list[int] = []

    async def listener(wait: float, retry: int, max_retries: int) -> None:
        if retry == 1:
            await hung.wait()
        sent.append(retry)

    reporter = MutationRetryReporter(listener)
    reporter.report(8.0, 1)
    reporter.report(8.0, 2)
    first, second = sorted(reporter.pending, key=lambda t: t is reporter._last)
    await asyncio.sleep(0)
    first.cancel()
    await asyncio.wait_for(reporter.drain(), timeout=5)
    assert first.cancelled()
    # The chained report still goes out once the one before it is gone.
    assert not second.cancelled() and second.exception() is None
    assert sent == [2]


@pytest.mark.asyncio
async def test_drain_drops_a_report_that_never_finishes() -> None:
    from plain.client import MutationRetryReporter

    hung = asyncio.Event()

    async def listener(wait: float, retry: int, max_retries: int) -> None:
        await hung.wait()

    reporter = MutationRetryReporter(listener)
    reporter.report(8.0, 1)
    with patch("plain.client.RETRY_REPORT_DRAIN_TIMEOUT_SECONDS", 0.01):
        await asyncio.wait_for(reporter.drain(), timeout=5)
    # Cancelled and finished by the time drain returns.
    await asyncio.sleep(0)
    assert not reporter.pending


@pytest.mark.asyncio
async def test_no_report_task_is_created_outside_an_action_run() -> None:
    from plain.client import MutationRetryReporter, mutation_retry_listener

    calls, handler = _sequence(_429(SLOW_DOWN), _ok())
    client = _client(handler)
    assert mutation_retry_listener.get() is None
    with (
        _redis_off(),
        patch(CLIENT_SLEEP, new=AsyncMock()),
        patch.object(MutationRetryReporter, "report") as report,
        patch("plain.client.asyncio.create_task") as create_task,
    ):
        assert await _mutate(client) == {"ok": True}
    assert len(calls) == 2
    report.assert_not_called()
    create_task.assert_not_called()


def test_retry_after_is_not_raised_to_the_doubling_floor() -> None:
    from plain.client import _mutation_retry_wait

    # On retry 3 the fallback would be 8s, but Plain's retry-after wins.
    assert _mutation_retry_wait(_429({"retry-after": "1"}), retry=3) == 2.0
