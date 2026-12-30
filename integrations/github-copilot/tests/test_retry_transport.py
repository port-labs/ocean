import time
from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from loguru import logger
from port_ocean.helpers.retry import SKIP_RETRY_EXTENSION_KEY, RetryConfig

from clients.retry_transport import (
    MAX_RATE_LIMIT_WAIT_SECONDS,
    AgentTasksBudget,
    GitHubRetryTransport,
)

URL = "https://api.github.com/agents/repos/my-org/my-repo/tasks"
SECONDARY_MESSAGE = (
    "You have exceeded a secondary rate limit. Please wait a few minutes "
    "before you try again."
)
PERMISSION_MESSAGE = "Resource not accessible by personal access token"


def _response(
    status_code: int, headers: dict[str, str] | None = None, message: str = ""
) -> httpx.Response:
    return httpx.Response(
        status_code,
        headers=headers or {},
        json={"message": message} if message else {},
        request=httpx.Request("GET", URL),
    )


def _reset_in(seconds: int) -> str:
    return str(int(time.time()) + seconds)


@pytest.mark.parametrize(
    ("status_code", "headers", "message", "expected"),
    [
        (429, {}, "", True),
        (
            403,
            {"x-ratelimit-remaining": "0", "x-ratelimit-reset": _reset_in(30)},
            "",
            True,
        ),
        (403, {"x-ratelimit-remaining": "4000", "retry-after": "30"}, "", True),
        (403, {"x-ratelimit-remaining": "4000"}, SECONDARY_MESSAGE, True),
        (403, {}, "API rate limit exceeded for user ID 1.", True),
        (403, {}, "You have triggered an abuse detection mechanism.", True),
        (403, {"x-ratelimit-remaining": "59"}, PERMISSION_MESSAGE, False),
        (403, {"x-ratelimit-remaining": "59"}, "", False),
        (404, {"x-ratelimit-remaining": "0"}, "", False),
    ],
)
def test_is_rate_limit_response(
    status_code: int, headers: dict[str, str], message: str, expected: bool
) -> None:
    assert (
        GitHubRetryTransport.is_rate_limit_response(
            _response(status_code, headers, message)
        )
        is expected
    )


def test_is_rate_limit_response_handles_a_non_json_body() -> None:
    response = httpx.Response(
        403, content=b"<html>Forbidden</html>", request=httpx.Request("GET", URL)
    )
    assert GitHubRetryTransport.is_rate_limit_response(response) is False


def test_wait_uses_retry_after_first() -> None:
    headers = {
        "retry-after": "30",
        "x-ratelimit-remaining": "0",
        "x-ratelimit-reset": _reset_in(500),
    }
    assert GitHubRetryTransport.rate_limit_wait_seconds(headers, attempt=1) == 30


def test_wait_until_reset_when_budget_is_exhausted() -> None:
    headers = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": _reset_in(20)}
    assert GitHubRetryTransport.rate_limit_wait_seconds(
        headers, attempt=1
    ) == pytest.approx(21, abs=1.5)


def test_wait_for_secondary_limit_without_headers_grows_and_is_capped() -> None:
    # x-ratelimit-reset belongs to the primary budget here, so it's ignored.
    headers = {"x-ratelimit-remaining": "4000", "x-ratelimit-reset": _reset_in(3000)}
    assert GitHubRetryTransport.rate_limit_wait_seconds(headers, attempt=1) == 60
    assert GitHubRetryTransport.rate_limit_wait_seconds(headers, attempt=3) == 240
    assert GitHubRetryTransport.rate_limit_wait_seconds(headers, attempt=10) == 900


def _client(
    responses: list[httpx.Response], budget: AgentTasksBudget | None = None
) -> tuple[httpx.AsyncClient, list[Any]]:
    sent: list[Any] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        response = responses[len(sent) - 1]
        return httpx.Response(
            response.status_code, headers=response.headers, content=response.content
        )

    transport = GitHubRetryTransport(
        wrapped_transport=httpx.MockTransport(handler),
        retry_config=RetryConfig(
            max_backoff_wait=MAX_RATE_LIMIT_WAIT_SECONDS, apply_sync_tier_jitter=False
        ),
        logger=logger,
        agent_tasks_budget=budget,
    )
    return httpx.AsyncClient(transport=transport), sent


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("rate_limited", "expected_sleep"),
    [
        # Built by the test, because a reset time set while pytest loads this file
        # is already partly over when the test runs.
        (
            lambda: _response(
                403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": _reset_in(20)}
            ),
            21,
        ),
        (
            lambda: _response(
                403, {"x-ratelimit-remaining": "4000"}, SECONDARY_MESSAGE
            ),
            60,
        ),
        (lambda: _response(403, {"retry-after": "7"}), 7),
        (lambda: _response(429, {"retry-after": "5"}), 5),
    ],
)
async def test_transport_waits_and_retries_rate_limits(
    rate_limited: Callable[[], httpx.Response], expected_sleep: float
) -> None:
    client, sent = _client([rate_limited(), _response(200)])
    sleep = AsyncMock()
    with patch("port_ocean.helpers.retry.asyncio.sleep", new=sleep):
        response = await client.get(URL)

    assert response.status_code == 200
    assert len(sent) == 2
    sleep.assert_awaited_once()
    assert sleep.await_args is not None
    assert sleep.await_args.args[0] == pytest.approx(expected_sleep, abs=1.5)


@pytest.mark.asyncio
async def test_transport_does_not_retry_permission_403() -> None:
    client, sent = _client(
        [_response(403, {"x-ratelimit-remaining": "59"}, PERMISSION_MESSAGE)]
    )
    sleep = AsyncMock()
    with patch("port_ocean.helpers.retry.asyncio.sleep", new=sleep):
        response = await client.get(URL)

    assert response.status_code == 403
    assert response.json() == {"message": PERMISSION_MESSAGE}
    assert len(sent) == 1
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_transport_does_not_wait_for_the_reset_after_a_server_error() -> None:
    client, sent = _client(
        [_response(502, {"x-ratelimit-reset": _reset_in(3000)}), _response(200)]
    )
    sleep = AsyncMock()
    with patch("port_ocean.helpers.retry.asyncio.sleep", new=sleep):
        await client.get(URL)

    assert len(sent) == 2
    assert sleep.await_args is not None
    assert sleep.await_args.args[0] < 1


def _budget(resource: str, remaining: int) -> dict[str, str]:
    return {
        "x-ratelimit-resource": resource,
        "x-ratelimit-remaining": str(remaining),
        "x-ratelimit-reset": _reset_in(30),
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["GET", "POST"])
@pytest.mark.parametrize("skip_retry", [True, False])
async def test_transport_records_only_the_agent_tasks_budget(
    method: str, skip_retry: bool
) -> None:
    budget = AgentTasksBudget()
    assert budget.seconds_until_available(5) == 0
    client, _ = _client(
        [
            _response(200, _budget("mission_control", 3)),
            _response(200, _budget("core", 4000)),
            _response(200),
        ],
        budget,
    )

    for _ in range(3):
        await client.request(
            method, URL, extensions={SKIP_RETRY_EXTENSION_KEY: skip_retry}
        )

    assert budget.seconds_until_available(5) == pytest.approx(30, abs=1.5)
    assert budget.seconds_until_available(3) == 0


@pytest.mark.asyncio
async def test_transport_records_a_budget_before_waiting_for_it() -> None:
    budget = AgentTasksBudget()
    client, _ = _client(
        [_response(403, _budget("mission_control", 0)), _response(200)], budget
    )
    waits: list[float] = []

    async def sleep(_: float) -> None:
        waits.append(budget.seconds_until_available(5))

    with patch("port_ocean.helpers.retry.asyncio.sleep", new=sleep):
        await client.get(URL)

    assert waits == [pytest.approx(30, abs=1.5)]
