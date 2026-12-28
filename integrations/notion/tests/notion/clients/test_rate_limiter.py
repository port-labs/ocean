import asyncio
import time

from notion.clients.rate_limiter import NotionRateLimiter


async def test_paces_requests_to_the_configured_rate() -> None:
    limiter = NotionRateLimiter(requests_per_second=20, max_concurrent=5)
    started: list[float] = []

    async def call() -> None:
        async with limiter:
            started.append(time.monotonic())

    await asyncio.gather(*(call() for _ in range(5)))
    gaps = [b - a for a, b in zip(sorted(started), sorted(started)[1:])]
    assert all(gap >= 0.04 for gap in gaps)  # 1/20 s, with timer slack


async def test_caps_concurrency() -> None:
    limiter = NotionRateLimiter(requests_per_second=1000, max_concurrent=2)
    running = 0
    peak = 0

    async def call() -> None:
        nonlocal running, peak
        async with limiter:
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.01)
            running -= 1

    await asyncio.gather(*(call() for _ in range(6)))
    assert peak == 2
