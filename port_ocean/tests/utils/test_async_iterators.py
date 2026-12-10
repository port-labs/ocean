import asyncio
from collections.abc import AsyncGenerator
from functools import partial
from typing import Any

import pytest

from port_ocean.utils import async_iterators
from port_ocean.exceptions.core import OceanAbortException
from port_ocean.utils.async_iterators import (
    find_first_match_in_generator,
    semaphore_async_iterator,
    stream_async_iterators_tasks,
    stream_independent_async_iterators,
    throttle_batch_operation,
)


async def _yield_items(*items: int) -> AsyncGenerator[int, None]:
    for item in items:
        await asyncio.sleep(0)
        yield item


async def _fail_after_first() -> AsyncGenerator[int, None]:
    yield 1
    raise RuntimeError("Iterator page failed")


async def _fail_abort() -> AsyncGenerator[int, None]:
    if False:
        yield 0
    raise OceanAbortException("tree fetch failed")


async def _cancel_after_first() -> AsyncGenerator[int, None]:
    yield 1
    raise asyncio.CancelledError()


async def _fail_immediately() -> AsyncGenerator[int, None]:
    should_fail = True
    if should_fail:
        raise RuntimeError("Iterator failed")
    yield 1


async def _yield_many_items() -> AsyncGenerator[int, None]:
    for item in range(100):
        yield item


async def _yield_then_fail_while_backpressured() -> AsyncGenerator[int, None]:
    yield 0
    yield 1
    raise RuntimeError("Iterator failed while backpressured")


async def _slow_to_cancel() -> AsyncGenerator[int, None]:
    yield 0
    try:
        await asyncio.sleep(3600)
    except asyncio.CancelledError:
        await asyncio.sleep(0.1)


@pytest.mark.asyncio
async def test_throttle_batch_operation_limits_concurrency() -> None:
    max_concurrency = 3
    concurrent_tasks = 0
    max_concurrent_tasks = 0
    lock = asyncio.Lock()

    async def operation(value: int) -> int:
        nonlocal concurrent_tasks, max_concurrent_tasks

        async with lock:
            concurrent_tasks += 1
            max_concurrent_tasks = max(max_concurrent_tasks, concurrent_tasks)

        await asyncio.sleep(0.05)

        async with lock:
            concurrent_tasks -= 1

        return value

    results = await throttle_batch_operation(
        [partial(operation, value) for value in range(10)],
        max_concurrency,
    )

    assert results == list(range(10))
    assert max_concurrent_tasks <= max_concurrency
    assert concurrent_tasks == 0


@pytest.mark.asyncio
async def test_throttle_batch_operation_rejects_invalid_concurrency() -> None:
    with pytest.raises(ValueError, match="concurrency must be at least 1"):
        await throttle_batch_operation([], 0)


@pytest.mark.asyncio
async def test_semaphore_async_iterator() -> None:
    max_concurrency = 5
    semaphore = asyncio.BoundedSemaphore(max_concurrency)

    concurrent_tasks = 0
    max_concurrent_tasks = 0
    lock = asyncio.Lock()  # Protect shared variables

    num_tasks = 20

    async def mock_function() -> AsyncGenerator[str, None]:
        nonlocal concurrent_tasks, max_concurrent_tasks

        async with lock:
            concurrent_tasks += 1
            if concurrent_tasks > max_concurrent_tasks:
                max_concurrent_tasks = concurrent_tasks

        await asyncio.sleep(0.1)
        yield "result"

        async with lock:
            concurrent_tasks -= 1

    async def consume_iterator(async_iterator: Any) -> None:
        async for _ in async_iterator:
            pass

    tasks = [
        consume_iterator(semaphore_async_iterator(semaphore, mock_function))
        for _ in range(num_tasks)
    ]
    await asyncio.gather(*tasks)

    assert (
        max_concurrent_tasks <= max_concurrency
    ), f"Max concurrent tasks {max_concurrent_tasks} exceeded semaphore limit {max_concurrency}"
    assert concurrent_tasks == 0, "Not all tasks have completed"


async def _track_closing(
    name: str,
    closed: list[str],
    started: asyncio.Event,
    *items: int,
    wait_for: asyncio.Event | None = None,
    hang: bool = False,
) -> AsyncGenerator[int, None]:
    started.set()
    try:
        if wait_for is not None:
            await wait_for.wait()
        for item in items:
            yield item
        if hang:
            await asyncio.sleep(3600)
    finally:
        closed.append(name)


async def test_stream_async_iterators_tasks_streams_all_items() -> None:
    items = [
        item
        async for item in stream_async_iterators_tasks(
            _yield_items(1, 2), _yield_items(3), _yield_items(4, 5, 6)
        )
    ]

    assert sorted(items) == [1, 2, 3, 4, 5, 6]


async def test_stream_async_iterators_tasks_without_iterators_yields_nothing() -> None:
    assert [item async for item in stream_async_iterators_tasks()] == []


async def test_stream_async_iterators_tasks_single_iterator_keeps_order() -> None:
    items = [item async for item in stream_async_iterators_tasks(_yield_items(3, 1, 2))]

    assert items == [3, 1, 2]


async def test_stream_async_iterators_tasks_yields_items_as_they_are_ready() -> None:
    fast_item_taken = asyncio.Event()

    async def waits_for_fast() -> AsyncGenerator[str, None]:
        await fast_item_taken.wait()
        yield "slow"

    async def fast() -> AsyncGenerator[str, None]:
        yield "fast"
        fast_item_taken.set()

    items = [
        item async for item in stream_async_iterators_tasks(waits_for_fast(), fast())
    ]

    assert items == ["fast", "slow"]


async def test_stream_async_iterators_tasks_fails_fast_with_original_error() -> None:
    closed: list[str] = []
    items: list[int] = []
    sibling_started = asyncio.Event()

    async def fails_once_sibling_started() -> AsyncGenerator[int, None]:
        await sibling_started.wait()
        yield 1
        raise RuntimeError("Iterator page failed")

    with pytest.raises(RuntimeError, match="Iterator page failed"):
        async for item in stream_async_iterators_tasks(
            fails_once_sibling_started(),
            _track_closing("sibling", closed, sibling_started, hang=True),
        ):
            items.append(item)

    assert items == [1]
    assert closed == ["sibling"]


async def test_stream_async_iterators_tasks_does_not_wrap_ocean_abort() -> None:
    with pytest.raises(OceanAbortException, match="tree fetch failed"):
        async for _ in stream_async_iterators_tasks(_fail_abort(), _yield_many_items()):
            pass


async def test_stream_async_iterators_tasks_closes_sources_on_break() -> None:
    closed: list[str] = []
    first_started = asyncio.Event()
    second_started = asyncio.Event()

    iterator = stream_async_iterators_tasks(
        _track_closing(
            "first", closed, first_started, *range(100), wait_for=second_started
        ),
        _track_closing("second", closed, second_started, *range(100)),
    )
    async for _ in iterator:
        break
    await asyncio.wait_for(iterator.aclose(), timeout=1)  # type: ignore[attr-defined]

    assert sorted(closed) == ["first", "second"]


async def test_stream_async_iterators_tasks_closes_all_sources_when_one_cleanup_fails() -> (
    None
):
    closed: list[str] = []

    async def failing_cleanup() -> AsyncGenerator[int, None]:
        try:
            yield 1
        finally:
            closed.append("failing")
            raise ValueError("cleanup failed")

    async def clean() -> AsyncGenerator[int, None]:
        try:
            yield 2
        finally:
            closed.append("clean")

    iterator = stream_async_iterators_tasks(failing_cleanup(), clean())
    await anext(iterator)  # type: ignore[call-overload]

    with pytest.raises(ValueError, match="cleanup failed"):
        await iterator.aclose()  # type: ignore[attr-defined]
    assert sorted(closed) == ["clean", "failing"]


async def test_stream_async_iterators_tasks_propagates_outer_cancellation() -> None:
    closed: list[str] = []
    first_started = asyncio.Event()
    second_started = asyncio.Event()

    async def consume() -> None:
        async for _ in stream_async_iterators_tasks(
            _track_closing("first", closed, first_started, hang=True),
            _track_closing("second", closed, second_started, hang=True),
        ):
            pass

    consumer = asyncio.create_task(consume())
    await first_started.wait()
    await second_started.wait()
    consumer.cancel()

    with pytest.raises(asyncio.CancelledError):
        await consumer
    assert sorted(closed) == ["first", "second"]


async def test_stream_async_iterators_tasks_reads_at_most_one_item_ahead() -> None:
    produced = 0

    async def counting() -> AsyncGenerator[int, None]:
        nonlocal produced
        for item in range(100):
            produced += 1
            yield item

    iterator = stream_async_iterators_tasks(counting(), _yield_items(1000))

    assert await anext(iterator) in (0, 1000)  # type: ignore[call-overload]
    await asyncio.sleep(0.05)
    assert produced <= 2
    await iterator.aclose()  # type: ignore[attr-defined]


async def test_stream_async_iterators_tasks_releases_semaphores_on_failure() -> None:
    semaphore = asyncio.BoundedSemaphore(2)

    with pytest.raises(RuntimeError, match="Iterator page failed"):
        async for _ in stream_async_iterators_tasks(
            semaphore_async_iterator(semaphore, _fail_after_first),
            semaphore_async_iterator(semaphore, _yield_many_items),
        ):
            pass

    assert not semaphore.locked()
    await asyncio.wait_for(semaphore.acquire(), timeout=1)
    await asyncio.wait_for(semaphore.acquire(), timeout=1)


async def test_stream_independent_async_iterators_streams_successful_items() -> None:
    items = [
        item
        async for item in stream_independent_async_iterators(
            _yield_items(1, 2), _yield_items(3), context="test sync"
        )
    ]

    assert sorted(items) == [1, 2, 3]


async def test_stream_independent_async_iterators_wraps_ocean_abort_in_exception_group() -> (
    None
):
    with pytest.raises(ExceptionGroup) as exc_info:
        async for _ in stream_independent_async_iterators(
            _fail_abort(), context="file"
        ):
            pass

    assert "file failed with 1 error(s)" in str(exc_info.value)
    assert isinstance(exc_info.value.exceptions[0], OceanAbortException)
    assert str(exc_info.value.exceptions[0]) == "tree fetch failed"


async def test_stream_independent_async_iterators_defers_failures_until_finish() -> (
    None
):
    items: list[int] = []

    with pytest.raises(ExceptionGroup) as exc_info:
        async for item in stream_independent_async_iterators(
            _fail_after_first(), _yield_items(2, 3), context="test sync"
        ):
            items.append(item)

    assert sorted(items) == [1, 2, 3]
    assert "test sync failed with 1 error(s)" in str(exc_info.value)
    assert isinstance(exc_info.value.exceptions[0], RuntimeError)


async def test_stream_independent_async_iterators_handles_independent_cancellation() -> (
    None
):
    items = [
        item
        async for item in stream_independent_async_iterators(
            _cancel_after_first(), _yield_items(2, 3), context="test sync"
        )
    ]

    assert sorted(items) == [1, 2, 3]


async def test_stream_independent_async_iterators_collects_multiple_failures() -> None:
    with pytest.raises(ExceptionGroup) as exc_info:
        async for _ in stream_independent_async_iterators(
            _fail_immediately(), _fail_after_first(), context="test sync"
        ):
            pass

    assert len(exc_info.value.exceptions) == 2


async def test_stream_independent_async_iterators_closes_while_backpressured() -> None:
    iterator = stream_independent_async_iterators(
        _yield_many_items(), context="test sync"
    )

    assert await anext(iterator) == 0
    await asyncio.wait_for(iterator.aclose(), timeout=1)


async def test_stream_independent_async_iterators_closes_while_error_is_backpressured() -> (
    None
):
    iterator = stream_independent_async_iterators(
        _yield_then_fail_while_backpressured(), context="test sync"
    )

    assert await anext(iterator) == 0
    await asyncio.sleep(0)
    await asyncio.wait_for(iterator.aclose(), timeout=1)


async def test_stream_independent_async_iterators_cleanup_wait_is_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(async_iterators, "CANCELLED_TASK_CLEANUP_TIMEOUT", 0.01)
    iterator = stream_independent_async_iterators(
        _slow_to_cancel(), context="test sync"
    )

    assert await anext(iterator) == 0
    await asyncio.wait_for(iterator.aclose(), timeout=1)
    await asyncio.sleep(0.2)


async def _batched_pages(*pages: list[int]) -> AsyncGenerator[list[int], None]:
    for page in pages:
        yield page


async def test_find_first_match_in_generator_returns_match() -> None:
    result = await find_first_match_in_generator(
        _batched_pages([1, 2], [3, 4]),
        lambda item: item == 3,
    )
    assert result == 3


async def test_find_first_match_in_generator_returns_none_when_missing() -> None:
    result = await find_first_match_in_generator(
        _batched_pages([1, 2], [3, 4]),
        lambda item: item == 99,
    )
    assert result is None
