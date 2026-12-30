import math
import time
from collections.abc import Mapping
from typing import Any

import httpx
from port_ocean.helpers.retry import RetryTransport

RATE_LIMIT_STATUS_CODES = (403, 429)

# The Agent Tasks API's own budget: 60 requests per 60 seconds.
AGENT_TASKS_RESOURCE = "mission_control"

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


class AgentTasksBudget:
    """What GitHub last reported of the Agent Tasks API's rate limit budget."""

    def __init__(self) -> None:
        self._remaining: int | None = None
        self._resets_at = 0

    def record(self, headers: Mapping[str, str]) -> None:
        remaining = headers.get("x-ratelimit-remaining") or ""
        reset = headers.get("x-ratelimit-reset") or ""
        if (
            headers.get("x-ratelimit-resource") == AGENT_TASKS_RESOURCE
            and remaining.isdigit()
            and reset.isdigit()
        ):
            self._remaining, self._resets_at = int(remaining), int(reset)

    def seconds_until_available(self, min_remaining: int) -> float:
        """0 when enough requests are left, or when nothing is known yet."""
        if self._remaining is None or self._remaining >= min_remaining:
            return 0.0
        return float(max(math.ceil(self._resets_at - time.time()), 0))


class GitHubRetryTransport(RetryTransport):
    """Ocean's retry transport, plus GitHub's rate-limited 403s and wait rules."""

    def __init__(
        self,
        *args: Any,
        agent_tasks_budget: AgentTasksBudget | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self._agent_tasks_budget = agent_tasks_budget or AgentTasksBudget()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await super().handle_async_request(request)
        # Requests that aren't retried never reach after_retry_async.
        self._agent_tasks_budget.record(response.headers)
        return response

    async def after_retry_async(
        self, request: httpx.Request, response: httpx.Response, attempt: int
    ) -> None:
        # Before the transport waits, so that others see the empty budget.
        self._agent_tasks_budget.record(response.headers)

    @classmethod
    def is_rate_limit_response(cls, response: httpx.Response) -> bool:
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
        message = cls._error_message(response)
        return any(marker in message for marker in RATE_LIMIT_MESSAGE_MARKERS)

    @staticmethod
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

    @staticmethod
    def _error_message(response: httpx.Response) -> str:
        try:
            body = response.json()
        except (ValueError, httpx.ResponseNotRead):
            return ""
        message = body.get("message") if isinstance(body, dict) else None
        return message.lower() if isinstance(message, str) else ""

    async def _should_retry_async(self, response: httpx.Response) -> bool:
        if response.status_code == 403:
            await response.aread()
            return self.is_rate_limit_response(response)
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
                self.rate_limit_wait_seconds(headers, attempts_made),
                self._retry_config.max_backoff_wait,
            )
        return super()._calculate_sleep(attempts_made, headers, status_code)
