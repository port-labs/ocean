import asyncio
from typing import Any

import pytest

from plain.coalescing import CoalescedFetcher


class _Loader:
    """A loader whose calls are released one by one by the test."""

    def __init__(self) -> None:
        self.calls = 0
        self.gates: list[asyncio.Event] = []

    async def __call__(self) -> dict[str, Any]:
        self.calls += 1
        number = self.calls
        gate = asyncio.Event()
        self.gates.append(gate)
        await gate.wait()
        return {"call": number}

    async def release(self, index: int) -> None:
        while len(self.gates) <= index:
            await asyncio.sleep(0)
        self.gates[index].set()


async def test_a_single_request_fetches_once() -> None:
    fetcher = CoalescedFetcher()
    loader = _Loader()
    task = asyncio.create_task(fetcher.fetch("te_1", loader))
    await loader.release(0)
    assert await task == {"call": 1}
    assert loader.calls == 1


async def test_a_burst_during_a_fetch_shares_one_follow_up_fetch() -> None:
    fetcher = CoalescedFetcher()
    loader = _Loader()

    first = asyncio.create_task(fetcher.fetch("te_1", loader))
    await asyncio.sleep(0)  # the first fetch is now in flight
    burst = [asyncio.create_task(fetcher.fetch("te_1", loader)) for _ in range(5)]
    await asyncio.sleep(0)

    await loader.release(0)
    assert await first == {"call": 1}
    await loader.release(1)
    results = await asyncio.gather(*burst)

    # The five late requests are served by one fetch that started after they came.
    assert results == [{"call": 2}] * 5
    assert loader.calls == 2


async def test_a_request_after_the_fetch_finished_fetches_again() -> None:
    fetcher = CoalescedFetcher()
    loader = _Loader()
    first = asyncio.create_task(fetcher.fetch("te_1", loader))
    await loader.release(0)
    await first

    second = asyncio.create_task(fetcher.fetch("te_1", loader))
    await loader.release(1)
    assert await second == {"call": 2}


async def test_different_keys_do_not_wait_for_each_other() -> None:
    fetcher = CoalescedFetcher()
    loader_a, loader_b = _Loader(), _Loader()
    task_a = asyncio.create_task(fetcher.fetch("te_1", loader_a))
    task_b = asyncio.create_task(fetcher.fetch("te_2", loader_b))
    await loader_b.release(0)
    assert await task_b == {"call": 1}
    assert not task_a.done()
    await loader_a.release(0)
    assert await task_a == {"call": 1}


async def test_a_failed_fetch_does_not_serve_the_waiting_requests() -> None:
    fetcher = CoalescedFetcher()
    calls = {"n": 0}

    async def loader() -> dict[str, Any]:
        calls["n"] += 1
        await asyncio.sleep(0)
        if calls["n"] == 1:
            raise RuntimeError("boom")
        return {"call": calls["n"]}

    failing = asyncio.create_task(fetcher.fetch("te_1", loader))
    await asyncio.sleep(0)
    waiting = asyncio.create_task(fetcher.fetch("te_1", loader))

    with pytest.raises(RuntimeError):
        await failing
    assert await waiting == {"call": 2}


async def test_callers_get_independent_copies() -> None:
    fetcher = CoalescedFetcher()

    async def loader() -> dict[str, Any]:
        return {"fields": {"a": 1}}

    first = await fetcher.fetch("te_1", loader)
    first["fields"]["a"] = 99
    assert (await fetcher.fetch("te_1", loader))["fields"] == {"a": 1}


async def test_state_is_released_when_idle() -> None:
    fetcher = CoalescedFetcher()

    async def loader() -> dict[str, Any]:
        return {}

    await fetcher.fetch("te_1", loader)
    assert fetcher._states == {}
