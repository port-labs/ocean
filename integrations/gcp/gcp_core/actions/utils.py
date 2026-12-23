from collections.abc import Awaitable
from typing import TypeVar

from google.auth import exceptions as auth_exceptions
from port_ocean.exceptions.execution_manager import ActionExecutionError

from gcp_core.actions.exceptions import (
    TRANSPORT_FAILURES,
    AccessTokenError,
    MissingAccessTokenError,
    request_failed,
)
from gcp_core.utils import cloud_platform_token

# The agent's own words reach a Port run message untruncated.
MAX_AGENT_TEXT_CHARS = 2000

T = TypeVar("T")


async def access_token() -> str:
    """The credential every action reads, shared with the resync.

    Typed here rather than at each call site, so no credential failure reports a stack trace.
    """
    try:
        token = await cloud_platform_token.get()
    except auth_exceptions.GoogleAuthError as error:
        raise AccessTokenError(
            f"The integration's Google credentials could not be read: {error}"
        ) from error
    if not token:
        raise MissingAccessTokenError(
            "The integration's credentials returned no Google access token"
        )
    return token


async def attempt(
    work: Awaitable[T],
    doing: str,
    cut_off: type[ActionExecutionError] | None,
) -> T:
    """Run one call and translate a transport failure the one way, for a caller that has nothing
    else to catch. A call whose answer also has to be read, or whose failure means something other
    than "could not", keeps its own `except` and the wording that goes with it.

    `cut_off` carries no default on purpose. Every call states whether a failure it saw is
    definite, because a call that mutates cannot claim that and a read always can, and a default
    would let a new call site inherit the claim that is harder to justify.
    """
    try:
        return await work
    except TRANSPORT_FAILURES as error:
        raise request_failed(error, doing, cut_off) from error
