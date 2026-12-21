"""
GitHub rate limit handling on top of Ocean's retry transport.

GitHub answers an exhausted rate limit with 403 or 429. Ocean's transport only
retries 429, so this transport also retries 403s that are rate limits, and
waits as GitHub's docs say (Rate limits for the REST API, "Exceeding the rate
limit"):

- ``retry-after`` present: wait that many seconds.
- ``x-ratelimit-remaining: 0``: wait until ``x-ratelimit-reset``.
- Otherwise (a secondary limit with no headers): wait at least a minute, and
  longer on each retry.

A 403 that isn't a rate limit is a permission error and is not retried.
"""

import time
from collections.abc import Mapping

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.helpers.async_client import OceanAsyncClient
from port_ocean.helpers.retry import RetryConfig, RetryTransport

RATE_LIMIT_STATUS_CODES = (403, 429)

# Error messages GitHub sends with rate-limited responses: "API rate limit
# exceeded for ..." (primary), "You have exceeded a secondary rate limit ..."
# (secondary), and the older "abuse detection mechanism" (secondary).
RATE_LIMIT_MESSAGE_MARKERS = ("rate limit", "abuse detection")

SECONDARY_RATE_LIMIT_MIN_WAIT_SECONDS = 60.0
SECONDARY_RATE_LIMIT_MAX_WAIT_SECONDS = 900.0
RESET_BUFFER_SECONDS = 1.0

# The core budget resets hourly, so waiting for x-ratelimit-reset can take
# almost an hour. Ocean's default cap (60 s) would retry too early.
MAX_RATE_LIMIT_WAIT_SECONDS = 3600.0 + 60.0


def _error_message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except (ValueError, httpx.ResponseNotRead):
        return ""
    message = body.get("message") if isinstance(body, dict) else None
    return message.lower() if isinstance(message, str) else ""


def is_rate_limit_response(response: httpx.Response) -> bool:
    """
    True for a GitHub rate-limited response, primary or secondary.

    A 429 is always a rate limit. A 403 is one when it carries
    ``x-ratelimit-remaining: 0`` or ``retry-after``, or when its error message
    says so. Any other 403 is a permission error, such as "Resource not
    accessible by personal access token". The body must already be read.
    """
    if response.status_code == 429:
        return True
    if response.status_code != 403:
        return False
    headers = response.headers
    if (
        headers.get("x-ratelimit-remaining") == "0"
        or headers.get("retry-after") is not None
    ):
        return True
    message = _error_message(response)
    return any(marker in message for marker in RATE_LIMIT_MESSAGE_MARKERS)


def rate_limit_wait_seconds(headers: Mapping[str, str], attempt: int) -> float:
    """Seconds to wait before retry number ``attempt`` (1-based) of a rate-limited request."""
    retry_after = (headers.get("retry-after") or "").strip()
    if retry_after.isdigit():
        return float(retry_after)
    reset = (headers.get("x-ratelimit-reset") or "").strip()
    if headers.get("x-ratelimit-remaining") == "0" and reset.isdigit():
        return max(float(reset) - time.time(), 0.0) + RESET_BUFFER_SECONDS
    # A secondary limit with no headers. x-ratelimit-reset is still sent, but
    # it belongs to the primary budget, which isn't the one exhausted here.
    return min(
        SECONDARY_RATE_LIMIT_MIN_WAIT_SECONDS * 2 ** (attempt - 1),
        SECONDARY_RATE_LIMIT_MAX_WAIT_SECONDS,
    )


class GitHubRetryTransport(RetryTransport):
    """Ocean's retry transport, plus GitHub's rate-limited 403s and wait rules."""

    async def _should_retry_async(self, response: httpx.Response) -> bool:
        if response.status_code == 403:
            await response.aread()
            return is_rate_limit_response(response)
        return await super()._should_retry_async(response)

    def _should_retry(self, response: httpx.Response) -> bool:
        if response.status_code == 403:
            response.read()
            return is_rate_limit_response(response)
        return super()._should_retry(response)

    def _calculate_sleep(
        self,
        attempts_made: int,
        headers: httpx.Headers | Mapping[str, str],
        status_code: int | None = None,
    ) -> float:
        if status_code in RATE_LIMIT_STATUS_CODES:
            return min(
                rate_limit_wait_seconds(headers, attempts_made),
                self._retry_config.max_backoff_wait,
            )
        return super()._calculate_sleep(attempts_made, headers, status_code)

    def _log_before_retry(
        self,
        request: httpx.Request,
        sleep_time: float,
        response: httpx.Response | None,
        error: Exception | None,
    ) -> None:
        if response is None or response.status_code not in RATE_LIMIT_STATUS_CODES:
            super()._log_before_retry(request, sleep_time, response, error)
            return
        resource = response.headers.get("x-ratelimit-resource", "unknown")
        logger.bind(
            resource=resource,
            remaining=response.headers.get("x-ratelimit-remaining"),
            reset=response.headers.get("x-ratelimit-reset"),
            retry_after=response.headers.get("retry-after"),
        ).warning(
            f"GitHub '{resource}' rate limit hit ({response.status_code}) for "
            f"{request.method} {request.url.path}, retrying in {sleep_time:.1f}s"
        )


def create_github_http_client() -> OceanAsyncClient:
    return OceanAsyncClient(
        GitHubRetryTransport,
        retry_config=RetryConfig(
            max_backoff_wait=MAX_RATE_LIMIT_WAIT_SECONDS,
            # The waits come from GitHub's headers; stretching them by the
            # sync tier only delays the retry past the reset.
            apply_sync_tier_jitter=False,
        ),
        timeout=ocean.config.client_timeout,
    )
