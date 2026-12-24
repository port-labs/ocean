from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiobotocore.session import AioSession
from port_ocean.rate_limiting.models import CentralizedRateLimitState

from aws.auth.rate_limit import (
    MAX_COOLDOWN_SECONDS,
    AwsRateLimitHooks,
    attach_centralized_rate_limit,
)

MODULE = "aws.auth.rate_limit"
ACCOUNT_ID = "123456789012"
EVENT = "response-received.lambda.ListFunctions"
CONTEXT = {"client_region": "us-east-1"}
POOL = f"{ACCOUNT_ID}-lambda-us-east-1"
NOW = 1_000.0


def throttled(code: str = "TooManyRequestsException", status: int = 429) -> Any:
    return {
        "parsed_response": {"Error": {"Code": code}},
        "response_dict": {"status_code": status},
    }


def ok() -> Any:
    return {"parsed_response": {"Functions": []}, "response_dict": {"status_code": 200}}


@pytest.fixture
def limiter() -> Any:
    with patch(f"{MODULE}.ocean") as mock_ocean:
        mock_ocean.centralized_rate_limiter = MagicMock()
        yield mock_ocean


@pytest.fixture
def record() -> Any:
    with (
        patch(f"{MODULE}.record_centralized_rate_limit", new=AsyncMock()) as mock,
        patch(f"{MODULE}.time.time", return_value=NOW),
    ):
        yield mock


def test_pool_is_account_service_and_region() -> None:
    hooks = AwsRateLimitHooks(ACCOUNT_ID)

    assert hooks.pool(EVENT, CONTEXT) == POOL
    assert hooks.pool("request-created.iam.ListRoles", {"client_region": None}) == (
        f"{ACCOUNT_ID}-iam-global"
    )


@pytest.mark.asyncio
async def test_before_request_waits_on_the_pool() -> None:
    request = MagicMock(context=CONTEXT)

    with patch(f"{MODULE}.await_centralized_rate_limit", new=AsyncMock()) as wait:
        await AwsRateLimitHooks(ACCOUNT_ID).before_request(
            request=request, event_name="request-created.lambda.ListFunctions"
        )

    wait.assert_awaited_once_with(POOL)


@pytest.mark.asyncio
async def test_throttle_blocks_the_pool(limiter: Any, record: AsyncMock) -> None:
    await AwsRateLimitHooks(ACCOUNT_ID).after_response(
        event_name=EVENT, context=CONTEXT, **throttled()
    )

    record.assert_awaited_once_with(
        POOL,
        CentralizedRateLimitState(blocked_until=NOW + 1.0),
        is_rate_limited=True,
    )


@pytest.mark.asyncio
async def test_throttling_error_code_without_429_blocks(
    limiter: Any, record: AsyncMock
) -> None:
    await AwsRateLimitHooks(ACCOUNT_ID).after_response(
        event_name=EVENT, context=CONTEXT, **throttled("RequestLimitExceeded", 503)
    )

    record.assert_awaited_once()


@pytest.mark.asyncio
async def test_cooldown_doubles_up_to_the_cap_and_resets_on_success(
    limiter: Any, record: AsyncMock
) -> None:
    hooks = AwsRateLimitHooks(ACCOUNT_ID)

    for _ in range(7):
        await hooks.after_response(event_name=EVENT, context=CONTEXT, **throttled())
    await hooks.after_response(event_name=EVENT, context=CONTEXT, **ok())
    await hooks.after_response(event_name=EVENT, context=CONTEXT, **throttled())

    cooldowns = [call.args[1].blocked_until - NOW for call in record.await_args_list]
    assert cooldowns == [1, 2, 4, 8, 16, MAX_COOLDOWN_SECONDS, MAX_COOLDOWN_SECONDS, 1]


@pytest.mark.asyncio
async def test_other_responses_are_not_recorded(
    limiter: Any, record: AsyncMock
) -> None:
    hooks = AwsRateLimitHooks(ACCOUNT_ID)

    await hooks.after_response(event_name=EVENT, context=CONTEXT, **ok())
    await hooks.after_response(
        event_name=EVENT, context=CONTEXT, **throttled("AccessDeniedException", 403)
    )
    await hooks.after_response(
        event_name=EVENT, context=CONTEXT, parsed_response=None, response_dict=None
    )

    record.assert_not_awaited()


@pytest.mark.asyncio
async def test_nothing_is_recorded_without_the_centralized_limiter(
    record: AsyncMock,
) -> None:
    with patch(f"{MODULE}.ocean") as mock_ocean:
        mock_ocean.centralized_rate_limiter = None
        await AwsRateLimitHooks(ACCOUNT_ID).after_response(
            event_name=EVENT, context=CONTEXT, **throttled()
        )

    record.assert_not_awaited()


def test_attach_registers_both_handlers_once() -> None:
    session = AioSession()

    attach_centralized_rate_limit(session, ACCOUNT_ID)
    attach_centralized_rate_limit(session, ACCOUNT_ID)

    emitter = session.get_component("event_emitter")
    request_handlers = list(
        emitter._emitter._handlers.prefix_search("request-created.lambda.X")
    )
    response_handlers = list(
        emitter._emitter._handlers.prefix_search("response-received.lambda.X")
    )
    assert [h.__name__ for h in request_handlers].count("before_request") == 1
    assert [h.__name__ for h in response_handlers].count("after_response") == 1
