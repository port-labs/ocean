import asyncio
import time


class NotionRateLimiter:
    """Paces requests to Notion's documented average and caps concurrency.

    Notion allows an average of three requests per second per integration and
    answers 429 with Retry-After past that. Ocean's shared HTTP client already
    retries 429s and honours Retry-After; pacing here keeps a resync from
    hitting the limit in the first place.
    """

    def __init__(self, requests_per_second: float, max_concurrent: int) -> None:
        self._interval = 1.0 / requests_per_second
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._lock = asyncio.Lock()
        self._next_slot = 0.0

    async def __aenter__(self) -> "NotionRateLimiter":
        await self._semaphore.acquire()
        try:
            async with self._lock:
                now = time.monotonic()
                wait = self._next_slot - now
                self._next_slot = max(now, self._next_slot) + self._interval
            if wait > 0:
                await asyncio.sleep(wait)
        except BaseException:
            self._semaphore.release()
            raise
        return self

    async def __aexit__(self, *_: object) -> None:
        self._semaphore.release()
