from contextvars import ContextVar
from http import HTTPStatus

import httpx

from port_ocean.exceptions.identity_propagation import UserAuthRequiredError

_user_token: ContextVar[str | None] = ContextVar("user_token", default=None)


def set_user_token(token: str | None) -> None:
    """Record the token of the user the current run acts as, or None if there is none."""
    _user_token.set(token)


def get_user_token() -> str | None:
    return _user_token.get()


class UserTokenTransport(httpx.AsyncBaseTransport):
    """Asks the user to sign in again when the provider rejects their token.

    Sits below the retry transport, since retrying a rejected token cannot succeed.
    A 403 is not a rejection, as signing in again would not grant missing permissions.
    """

    def __init__(self, wrapped: httpx.AsyncBaseTransport, user_token: str) -> None:
        self._wrapped = wrapped
        self._authorization = f"Bearer {user_token}"

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await self._wrapped.handle_async_request(request)
        if (
            response.status_code == HTTPStatus.UNAUTHORIZED
            and request.headers.get("Authorization") == self._authorization
        ):
            await response.aclose()
            raise UserAuthRequiredError("The provider rejected the user's token")
        return response

    async def aclose(self) -> None:
        await self._wrapped.aclose()
