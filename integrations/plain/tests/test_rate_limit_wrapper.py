import time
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
from plain.exceptions import PlainRateLimitError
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


def test_429_without_retry_after_uses_oceans_default_block() -> None:
    wrapper = PlainRateLimitWrapper()
    with _reserve(None):
        state = wrapper._parse_centralized_state(
            _response(429, _headers(remaining=0)), context=""
        )
    assert state is not None and state.blocked_until is None
    assert wrapper._centralized_is_rate_limited(_response(429)) is True
    assert wrapper._centralized_is_rate_limited(_response(500)) is False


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
async def test_a_mutation_hitting_a_429_is_sent_once() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(429, text="slow down", headers={"retry-after": "1"})

    client = _client(handler)
    with (
        _redis_off(),
        patch("port_ocean.helpers.retry.asyncio.sleep", new=AsyncMock()),
        pytest.raises(PlainRateLimitError),
    ):
        await client.execute_mutation(
            "mutation M { m { error { message } } }", {}, "M", "m"
        )
    assert len(calls) == 1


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
async def test_redis_mode_mutation_429_marks_the_pool_rate_limited() -> None:
    now = 1_000_000.0
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(
            429, text="slow down", headers={**_headers(remaining=0), "retry-after": "7"}
        )

    client = _client(handler)
    wait, record, (redis, waits, records) = _shared_pool()
    with (
        redis,
        waits,
        records,
        _reserve(None),
        patch("plain.rate_limit_wrapper.time.time", return_value=now),
        pytest.raises(PlainRateLimitError),
    ):
        await _mutate(client)
    wait.assert_awaited_once()
    record.assert_awaited_once()
    assert record.await_args is not None
    pool, state = record.await_args.args
    assert pool == "graphql"
    assert record.await_args.kwargs == {"is_rate_limited": True}
    assert state.blocked_until == now + 7
    assert len(calls) == 1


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
async def test_local_mode_mutation_429_updates_the_local_status() -> None:
    client = _client(
        lambda request: httpx.Response(
            429, text="slow down", headers=_headers(remaining=0)
        )
    )
    with _redis_off(), pytest.raises(PlainRateLimitError):
        await _mutate(client)
    status = rate_limit.get_rate_limit_status()
    assert status is not None and status.remaining == 0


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
