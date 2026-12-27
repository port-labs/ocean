from contextvars import ContextVar
from http import HTTPStatus

import httpx

from port_ocean.exceptions.identity_propagation import UserAuthRequiredError

_user_token: ContextVar[str | None] = ContextVar("user_token", default=None)


def set_user_token(token: str | None) -> None:
    """Record the token of the user the current run acts as, or None if there is none."""
    _user_token.set(token)


def is_user_token_rejected(request: httpx.Request, response: httpx.Response) -> bool:
    """Whether the provider rejected the user's token, e.g. because it was revoked.

    A 403 does not count, as signing in again would not grant missing permissions.
    """
    token = _user_token.get()
    return (
        token is not None
        and response.status_code == HTTPStatus.UNAUTHORIZED
        and request.headers.get("Authorization") == f"Bearer {token}"
    )


class UserTokenTransport(httpx.AsyncHTTPTransport):
    """Asks the user to sign in again when the provider rejects their token.

    Sits below the retry transport, since retrying a rejected token cannot succeed.
    """

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await super().handle_async_request(request)
        if is_user_token_rejected(request, response):
            await response.aclose()
            raise UserAuthRequiredError("The provider rejected the user's token")
        return response
