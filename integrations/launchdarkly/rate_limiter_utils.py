"""LaunchDarkly API rate limit header parsing.

Header names and semantics:
https://launchdarkly.com/docs/home/account/rate-limiting
"""

from typing import NamedTuple

from pydantic import BaseModel, Field


def _parse_optional_float(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


class LaunchDarklyRateLimiterRequiredHeaders(BaseModel):
    """Response headers used for LaunchDarkly rate limiting."""

    x_ratelimit_route_limit: str | None = Field(
        default=None, alias="x-ratelimit-route-limit"
    )
    x_ratelimit_route_remaining: str | None = Field(
        default=None, alias="x-ratelimit-route-remaining"
    )
    x_ratelimit_global_limit: str | None = Field(
        default=None, alias="x-ratelimit-global-limit"
    )
    x_ratelimit_global_remaining: str | None = Field(
        default=None, alias="x-ratelimit-global-remaining"
    )
    x_ratelimit_reset: str | None = Field(default=None, alias="x-ratelimit-reset")
    retry_after: str | None = Field(default=None, alias="retry-after")


class LaunchDarklyRateLimitInfo(NamedTuple):
    limit: int | None
    remaining: int | None
    reset_at: float | None


def _quota_pair(
    limit_raw: str | None, remaining_raw: str | None
) -> tuple[float | None, float | None]:
    limit = _parse_optional_float(limit_raw)
    remaining = _parse_optional_float(remaining_raw)
    if limit is None and remaining is None:
        return None, None
    return limit, remaining


def quota_from_headers(
    headers: LaunchDarklyRateLimiterRequiredHeaders,
) -> tuple[int | None, int | None]:
    """Route quota when present, else the account global quota."""
    for limit_raw, remaining_raw in (
        (headers.x_ratelimit_route_limit, headers.x_ratelimit_route_remaining),
        (headers.x_ratelimit_global_limit, headers.x_ratelimit_global_remaining),
    ):
        limit_f, remaining_f = _quota_pair(limit_raw, remaining_raw)
        if limit_f is not None or remaining_f is not None:
            return (
                int(limit_f) if limit_f is not None else None,
                int(remaining_f) if remaining_f is not None else None,
            )
    return None, None


def reset_at_from_headers(
    headers: LaunchDarklyRateLimiterRequiredHeaders,
) -> float | None:
    """``X-Ratelimit-Reset`` is epoch milliseconds."""
    reset_ms = _parse_optional_float(headers.x_ratelimit_reset)
    if reset_ms is None:
        return None
    return reset_ms / 1000.0


def retry_after_seconds(
    headers: LaunchDarklyRateLimiterRequiredHeaders,
) -> float | None:
    retry_after = _parse_optional_float(headers.retry_after)
    if retry_after is None or retry_after < 0:
        return None
    return retry_after
