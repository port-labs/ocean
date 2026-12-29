# Rate Limiting Patterns

## Rate limiting is optional

**Implementing a rate limiter is optional.** Ocean's HTTP client (`OceanAsyncClient`) already retries 429 and 5xx responses with backoff and honors `Retry-After`. For most integrations that is enough.

Add a rate limiter only when the API publishes quota information (for example `X-RateLimit-Remaining` / `X-RateLimit-Reset` headers) and you want Ocean to pace requests before hitting a 429, including across pods through the centralized (Redis) limiter.

When you do add one, split it into two files under `clients/` (see [structure.md](structure.md)):

- **`rate_limiter.py`** — vendor-local logic only (semaphore, parse quota headers, proactive waits, throttle after 429/timeouts). No subclass of core types.
- **`rate_limit_wrapper.py`** — subclass `port_ocean.rate_limiting.RateLimitWrapper`; hold a `<Name>RateLimiter` instance and implement the abstract hooks for local vs Redis mode.

A `clients/rate_limiter/` package with `limiter.py` + `rate_limit_wrapper.py` is fine when the limiter grows (github, gitlab-v2).

| Scenario | What to do |
|----------|------------|
| No documented limits | Nothing. Rely on default retry handling; add a wrapper if 429s show up |
| API returns quota headers | Subclass `RateLimitWrapper` and pass it to `RetryConfig` |
| Concurrency cap only | Subclass `RateLimitWrapper` with an `asyncio.Semaphore` for the local slot |
| Different quotas per API (REST vs GraphQL) | One wrapper per API, each with its own `pool` name |

## How `RateLimitWrapper` works

`RateLimitWrapper` (`port_ocean/rate_limiting/rate_limit_wrapper.py`) is an abstract base class. The HTTP client holds one wrapper per API, and its `pool` argument names the Redis bucket (such as `"rest"`).

- **Redis mode** (`ocean.centralized_rate_limiter` is installed): `acquire()` waits for cross-pod admission, and `record_rate_limit_response()` publishes the quota parsed from response headers. Locally, only a concurrency slot is held.
- **Local mode** (no centralized limiter): the wrapper uses your `_local_acquire`, `_local_release` and `_local_ingest_response`.
- `async with wrapper:` holds an in-flight slot for the whole outbound call, including retries.
- Pass `redis_enabled=False` to the base `__init__` for a credential that must not share the Redis bucket (for example a user token).

### Members to implement

| Member | Purpose |
|--------|---------|
| `_local_acquire()` | Full local admission (concurrency plus quota pacing) |
| `_local_release(exc_type, exc_val, exc_tb)` | Release after `_local_acquire` |
| `_local_ingest_response(response, context)` | Update local state from a response |
| `_notify_transport_rate_limit_retry(response)` | Record a 429 before the transport sleeps |
| `_parse_centralized_state(response, context)` | Return a `CentralizedRateLimitState` from quota headers, or `None` when they are absent |
| `_centralized_is_rate_limited(response)` | `True` when the response should set the shared `blocked_until` (usually a 429) |
| `_local_is_close_to_rate_limit` (property) | Whether an action executor should pause |
| `_local_seconds_until_rate_limit_reset` (property) | How long that pause should be |

Also override `_local_acquire_concurrency` and `_local_release_concurrency` to take and release the semaphore. They are no-ops by default and are what runs in Redis mode.

## Minimal implementation

```python
import asyncio
import time
from http import HTTPStatus
from types import TracebackType

import httpx
from port_ocean.rate_limiting.models import CentralizedRateLimitState
from port_ocean.rate_limiting.rate_limit_wrapper import RateLimitWrapper

REST_POOL = "rest"
MAX_CONCURRENT_REQUESTS = 10
MIN_REMAINING_FOR_ACTIONS = 20


def _header_int(headers: httpx.Headers, name: str) -> int | None:
    raw = headers.get(name)
    try:
        return int(raw) if raw is not None else None
    except ValueError:
        return None


class ServiceRateLimitWrapper(RateLimitWrapper):
    def __init__(self, pool: str = REST_POOL) -> None:
        super().__init__(pool)
        self._semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)
        self._remaining: int | None = None
        self._reset_at: float | None = None

    # Local mode: concurrency slot (add quota pacing here if you need it)
    async def _local_acquire(self) -> None:
        await self._semaphore.acquire()

    async def _local_release(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self._semaphore.release()

    # Redis mode: same slot, no local quota sleeps (Redis already waited)
    async def _local_acquire_concurrency(self) -> None:
        await self._semaphore.acquire()

    async def _local_release_concurrency(
        self,
        _exc_type: type[BaseException] | None,
        _exc_val: BaseException | None,
        _exc_tb: TracebackType | None,
    ) -> None:
        self._semaphore.release()

    async def _local_ingest_response(
        self, response: httpx.Response, context: str
    ) -> None:
        self._remaining = _header_int(response.headers, "x-ratelimit-remaining")
        reset = _header_int(response.headers, "x-ratelimit-reset")
        self._reset_at = float(reset) if reset is not None else None

    async def _notify_transport_rate_limit_retry(
        self, response: httpx.Response
    ) -> None:
        await self._local_ingest_response(response, "transport-retry")

    def _parse_centralized_state(
        self, response: httpx.Response, context: str
    ) -> CentralizedRateLimitState | None:
        limit = _header_int(response.headers, "x-ratelimit-limit")
        remaining = _header_int(response.headers, "x-ratelimit-remaining")
        reset = _header_int(response.headers, "x-ratelimit-reset")  # unix timestamp
        if limit is None or remaining is None or reset is None:
            return None  # header-less response: don't overwrite good state
        reset_at = float(reset)
        return CentralizedRateLimitState(
            remaining=remaining,
            limit=limit,
            reset_at=reset_at,
            blocked_until=(
                reset_at if self._centralized_is_rate_limited(response) else None
            ),
        )

    def _centralized_is_rate_limited(self, response: httpx.Response) -> bool:
        return response.status_code == HTTPStatus.TOO_MANY_REQUESTS

    @property
    def _local_is_close_to_rate_limit(self) -> bool:
        return (
            self._remaining is not None
            and self._reset_at is not None
            and self._reset_at > time.time()
            and self._remaining < MIN_REMAINING_FOR_ACTIONS
        )

    @property
    def _local_seconds_until_rate_limit_reset(self) -> float:
        if not self._local_is_close_to_rate_limit or self._reset_at is None:
            return 0.0
        return max(self._reset_at - time.time(), 0.0)
```

Adjust the header names and the reset format (unix timestamp vs seconds from now) to the vendor's API.

## Wiring it into the client

Pass the wrapper to `RetryConfig`. `RetryTransport` then calls `acquire()` before each attempt and reports each response back to the wrapper. Wrap the outbound call in `async with` so the concurrency slot spans retries.

```python
from http import HTTPStatus
from typing import Any

from port_ocean.context.ocean import ocean
from port_ocean.helpers.async_client import OceanAsyncClient
from port_ocean.helpers.retry import RetryConfig


class ServiceClient:
    def __init__(self) -> None:
        self._rate_limiter = ServiceRateLimitWrapper(pool=REST_POOL)
        self.http_client = OceanAsyncClient(
            retry_config=RetryConfig(
                additional_retry_status_codes=[HTTPStatus.INTERNAL_SERVER_ERROR],
                retry_after_headers=["x-ratelimit-reset"],
                rate_limiter=self._rate_limiter,
            ),
            timeout=ocean.config.client_timeout,
        )

    async def send_api_request(self, endpoint: str) -> dict[str, Any]:
        async with self._rate_limiter:
            response = await self.http_client.get(endpoint)
            response.raise_for_status()
            return response.json()
```
