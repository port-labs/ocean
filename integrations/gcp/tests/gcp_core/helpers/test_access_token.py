import asyncio
from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import port_ocean.context.ocean as ocean_module
import pytest
from port_ocean.context.ocean import PortOceanContext, initialize_port_ocean_context

SCOPE = "https://www.googleapis.com/auth/cloud-platform"


@pytest.fixture(autouse=True)
def mock_ocean_context() -> Generator[None, None, None]:
    mock_app = MagicMock()
    mock_app.config.integration.config = {"search_all_resources_per_minute_quota": 100}
    mock_app.cache_provider = AsyncMock()
    mock_app.cache_provider.get.return_value = None
    initialize_port_ocean_context(mock_app)
    yield
    ocean_module._port_ocean = PortOceanContext(None)


@pytest.fixture
def access_token(mock_ocean_context: None) -> Any:
    import gcp_core.helpers.access_token

    return gcp_core.helpers.access_token


class FakeCredentials:
    """Stands in for google.auth credentials: valid until it says otherwise."""

    def __init__(self, token: str = "token", valid: bool = True) -> None:
        self.token = token
        self.valid = valid
        self.refreshes = 0

    def refresh(self, _request: Any) -> None:
        self.refreshes += 1
        self.valid = True
        self.token = f"token-{self.refreshes}"


@pytest.mark.asyncio
async def test_credentials_are_built_once_and_then_reused(access_token: Any) -> None:
    """Building Application Default Credentials is slow enough to do once."""
    build = MagicMock(return_value=(FakeCredentials(), "project"))
    with patch.object(access_token, "google_auth_default", build):
        token = access_token.AccessToken(SCOPE)
        assert [await token.get() for _ in range(5)] == ["token"] * 5

    assert build.call_count == 1


@pytest.mark.asyncio
async def test_concurrent_projects_build_once_between_them(access_token: Any) -> None:
    """`iterate_per_project` runs ten projects at once."""
    build = MagicMock(return_value=(FakeCredentials(), "project"))
    with patch.object(access_token, "google_auth_default", build):
        token = access_token.AccessToken(SCOPE)
        results = await asyncio.gather(*(token.get() for _ in range(10)))

    assert results == ["token"] * 10
    assert build.call_count == 1


@pytest.mark.asyncio
async def test_an_expired_credential_is_refreshed_rather_than_rebuilt(
    access_token: Any,
) -> None:
    """The credential tracks its own expiry, so nothing here guesses a lifetime."""
    credentials = FakeCredentials()
    build = MagicMock(return_value=(credentials, "project"))
    with patch.object(access_token, "google_auth_default", build):
        token = access_token.AccessToken(SCOPE)
        assert await token.get() == "token"

        credentials.valid = False
        assert await token.get() == "token-1"

    assert credentials.refreshes == 1
    assert build.call_count == 1


@pytest.mark.asyncio
async def test_a_credential_with_no_token_reads_as_no_token(access_token: Any) -> None:
    build = MagicMock(return_value=(FakeCredentials(token=""), "project"))
    with patch.object(access_token, "google_auth_default", build):
        assert await access_token.AccessToken(SCOPE).get() is None
