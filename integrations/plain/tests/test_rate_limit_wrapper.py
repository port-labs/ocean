import asyncio
import time
from contextlib import ExitStack
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from port_ocean.helpers.retry import RetryConfig, RetryTransport

from plain.constants import RATE_LIMIT_POOL
from plain.exceptions import PlainHTTPError, PlainRateLimitError
from plain.rate_limit_wrapper import PlainRateLimitWrapper

API_URL = "https://core-api.uk.plain.com/graphql/v1"
WRAPPER_OCEAN = "port_ocean.rate_limiting.rate_limit_wrapper.ocean"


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


def _redis_on() -> Any:
    return patch(WRAPPER_OCEAN, SimpleNamespace(centralized_rate_limiter=object()))


def _redis_off() -> Any:
    return patch(WRAPPER_OCEAN, SimpleNamespace(centralized_rate_limiter=None))


# Publishing Plain's headers


def test_uses_the_graphql_pool() -> None:
    assert PlainRateLimitWrapper().pool == RATE_LIMIT_POOL == "graphql"


def test_publishes_plains_quota_as_reported() -> None:
    state = PlainRateLimitWrapper()._parse_centralized_state(
        _response(headers=_headers(remaining=900, limit=1000, reset_in=30)),
        context="",
    )
    assert state is not None
    assert (state.remaining, state.limit) == (900, 1000)
    assert state.reset_at is not None
    assert 25 < state.reset_at - time.time() <= 30
    assert state.blocked_until is None


def test_429_leaves_the_block_period_to_oceans_default() -> None:
    wrapper = PlainRateLimitWrapper()
    with_headers = wrapper._parse_centralized_state(
        _response(429, {**_headers(remaining=0), "retry-after": "12"}), context=""
    )
    assert with_headers is not None and with_headers.blocked_until is None
    headerless = wrapper._parse_centralized_state(_response(429), context="")
    assert headerless is not None
    assert headerless.blocked_until is None and headerless.remaining is None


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


def test_executor_hooks_never_pause() -> None:
    wrapper = PlainRateLimitWrapper()
    for mode in (_redis_on(), _redis_off()):
        with mode:
            assert wrapper.is_close_to_rate_limit() is False
            assert wrapper.seconds_until_rate_limit_reset() == 0.0


@pytest.mark.asyncio
async def test_redis_mode_acquire_waits_on_the_shared_pool() -> None:
    wait = AsyncMock()
    with (
        _redis_on(),
        patch(
            "port_ocean.rate_limiting.rate_limit_wrapper.await_centralized_rate_limit",
            wait,
        ),
    ):
        wrapper = PlainRateLimitWrapper()
        async with wrapper:
            await wrapper.acquire()
    wait.assert_awaited_once_with("graphql")


@pytest.mark.asyncio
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
    with redis, waits, records:
        await _mutate(client)
    wait.assert_awaited_once_with("graphql")
    record.assert_awaited_once()
    assert record.await_args is not None
    assert record.await_args.kwargs == {"is_rate_limited": False}


@pytest.mark.asyncio
async def test_a_probe_waits_on_and_records_the_pool_once() -> None:
    client = _client(
        lambda request: httpx.Response(
            200, json={"data": {"ok": {}}}, headers=_headers()
        )
    )
    wait, record, (redis, waits, records) = _shared_pool()
    with redis, waits, records:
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
    with redis, waits, records:
        await client.execute("query { ok }")
    wait.assert_awaited_once()
    record.assert_awaited_once()


CLIENT_SLEEP = "plain.client.asyncio.sleep"
SLOW_DOWN = {"retry-after": "7"}


@pytest.mark.asyncio
def _sequence(*responses: httpx.Response) -> tuple[list[httpx.Request], Any]:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return responses[min(len(calls), len(responses)) - 1]

    return calls, handler


def _mode(redis_on: bool) -> ExitStack:
    """Redis on (shared pool waits and records mocked) or the local limiter."""
    stack = ExitStack()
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
    sleep.assert_awaited_once_with(7.0)  # retry-after


@pytest.mark.asyncio
async def test_redis_mode_mutation_429_blocks_the_pool_and_is_resent() -> None:
    calls, handler = _sequence(_429({**_headers(remaining=0), **SLOW_DOWN}), _ok())
    client = _client(handler)
    wait, record, (redis, waits, records) = _shared_pool()
    with (
        redis,
        waits,
        records,
        patch(CLIENT_SLEEP, new=AsyncMock()) as sleep,
    ):
        assert await _mutate(client) == {"ok": True}
    assert len(calls) == 2
    sleep.assert_awaited_once_with(7.0)
    # Every attempt waits on and records the shared pool.
    assert wait.await_count == 2
    assert record.await_count == 2
    first, second = record.await_args_list
    pool, state = first.args
    assert pool == "graphql"
    assert first.kwargs == {"is_rate_limited": True}
    # The block period is Ocean's default.
    assert state.blocked_until is None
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
        (7.0, 1, 3),
        (7.0, 2, 3),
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
    assert reported == [(7.0, 1, 3)]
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
