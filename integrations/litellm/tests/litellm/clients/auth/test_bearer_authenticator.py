import pytest

from litellm.clients.auth.bearer_authenticator import BearerAuthenticator
from litellm.helpers.exceptions import LitellmConfigError


async def test_bearer_header_uses_the_token() -> None:
    headers = await BearerAuthenticator("secret-token").get_headers()

    assert headers["Authorization"] == "Bearer secret-token"
    assert headers["Accept"] == "application/json"
    assert "secret-token" not in headers["Accept"]


def test_empty_token_is_rejected() -> None:
    with pytest.raises(LitellmConfigError, match="litellmAccessToken"):
        BearerAuthenticator("  ")
