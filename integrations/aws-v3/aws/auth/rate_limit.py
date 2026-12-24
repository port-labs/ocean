"""Ocean's centralized rate limiter for AWS API calls.

aws-v3 calls AWS through aiobotocore, not Ocean's HTTP client, so the core
retry transport never sees these requests. These session event handlers wait
on the shared limiter before every attempt, botocore's own retries included,
and block the pool across pods when AWS throttles a request.

The pool is ``<account>-<service>-<region>``, for example
``123456789012-lambda-us-east-1``, which is the scope AWS throttles at.
"""

import time
from typing import Any

from aiobotocore.session import AioSession
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.rate_limiting.models import CentralizedRateLimitState
from port_ocean.rate_limiting.utils import (
    await_centralized_rate_limit,
    record_centralized_rate_limit,
)

# botocore's throttling codes (botocore.retries.standard.ThrottledRetryableChecker).
THROTTLING_ERROR_CODES = frozenset(
    {
        "BandwidthLimitExceeded",
        "EC2ThrottledException",
        "LimitExceededException",
        "PriorRequestNotComplete",
        "ProvisionedThroughputExceededException",
        "RequestLimitExceeded",
        "RequestThrottled",
        "RequestThrottledException",
        "SlowDown",
        "ThrottledException",
        "Throttling",
        "ThrottlingException",
        "TooManyRequestsException",
        "TransactionInProgressException",
    }
)
INITIAL_COOLDOWN_SECONDS = 1.0
MAX_COOLDOWN_SECONDS = 20.0
_HANDLER_ID = "ocean-centralized-rate-limit"


class AwsRateLimitHooks:
    """Session event handlers for one AWS account.

    AWS sends no quota headers, so a throttle blocks the pool for a cooldown
    that doubles with each consecutive throttle this pod sees on that pool,
    and resets on the next response that isn't throttled.
    """

    def __init__(self, account_id: str) -> None:
        self.account_id = account_id
        self._consecutive_throttles: dict[str, int] = {}

    def pool(self, event_name: str, context: dict[str, Any]) -> str:
        service = event_name.split(".")[1]
        region = context.get("client_region") or "global"
        return f"{self.account_id}-{service}-{region}"

    async def before_request(
        self, request: Any, event_name: str, **kwargs: Any
    ) -> None:
        await await_centralized_rate_limit(self.pool(event_name, request.context))

    async def after_response(
        self,
        event_name: str,
        parsed_response: dict[str, Any] | None,
        response_dict: dict[str, Any] | None,
        context: dict[str, Any],
        **kwargs: Any,
    ) -> None:
        if ocean.centralized_rate_limiter is None or parsed_response is None:
            return

        pool = self.pool(event_name, context)
        error_code = parsed_response.get("Error", {}).get("Code")
        status_code = (response_dict or {}).get("status_code")
        if error_code not in THROTTLING_ERROR_CODES and status_code != 429:
            self._consecutive_throttles.pop(pool, None)
            return

        throttles = self._consecutive_throttles.get(pool, 0) + 1
        self._consecutive_throttles[pool] = throttles
        cooldown = min(
            INITIAL_COOLDOWN_SECONDS * 2 ** (throttles - 1), MAX_COOLDOWN_SECONDS
        )
        logger.warning(
            "AWS throttled the request; blocking the centralized rate limit pool",
            pool=pool,
            error_code=error_code,
            cooldown_seconds=cooldown,
        )
        await record_centralized_rate_limit(
            pool,
            CentralizedRateLimitState(blocked_until=time.time() + cooldown),
            is_rate_limited=True,
        )


def attach_centralized_rate_limit(session: AioSession, account_id: str) -> None:
    """Register the handlers on ``session``; later calls for it are no-ops.

    Only clients created after this call inherit the handlers.
    """
    hooks = AwsRateLimitHooks(account_id)
    session.register(
        "request-created",
        hooks.before_request,
        unique_id=f"{_HANDLER_ID}-request-created",
    )
    session.register(
        "response-received",
        hooks.after_response,
        unique_id=f"{_HANDLER_ID}-response-received",
    )
