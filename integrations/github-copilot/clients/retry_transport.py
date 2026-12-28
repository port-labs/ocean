"""
GitHub rate limit handling on top of Ocean's retry transport, which only retries
429s. GitHub also answers an exhausted rate limit with 403, and documents how long
to wait (Rate limits for the REST API, "Exceeding the rate limit").
"""

import time
from collections.abc import Mapping

import httpx
from port_ocean.helpers.retry import RetryTransport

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

    def _ignore_retry_after_headers(self, status_code: int) -> bool:
        # GitHub sends x-ratelimit-reset with other errors too. Waiting for it
        # after a 502 could take an hour.
        return status_code not in RATE_LIMIT_STATUS_CODES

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
