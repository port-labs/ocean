import asyncio
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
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


@pytest.mark.asyncio
async def test_a_token_is_minted_once_and_then_reused(access_token: Any) -> None:
    """Rebuilding Application Default Credentials costs about 0.7s, so minting per
    request would spend a minute of a fifty-project resync on nothing else."""
    mint = AsyncMock(return_value="token")
    with patch.object(access_token, "_get_oauth_token", mint):
        token = access_token.AccessToken(SCOPE)
        assert [await token.get() for _ in range(5)] == ["token"] * 5

    assert mint.await_count == 1


@pytest.mark.asyncio
async def test_concurrent_projects_mint_once_between_them(access_token: Any) -> None:
    """`iterate_per_project` runs ten projects at once, and without the lock each would
    start its own mint before any of them finished."""
    started = asyncio.Event()

    async def slow_mint(_: str) -> str:
        started.set()
        await asyncio.sleep(0.01)
        return "token"

    mint = AsyncMock(side_effect=slow_mint)
    with patch.object(access_token, "_get_oauth_token", mint):
        token = access_token.AccessToken(SCOPE)
        results = await asyncio.gather(*(token.get() for _ in range(10)))

    assert results == ["token"] * 10
    assert mint.await_count == 1


@pytest.mark.asyncio
async def test_a_token_is_replaced_before_it_can_expire(access_token: Any) -> None:
    """Google access tokens last an hour and an org-wide resync can outlive that. A token
    held for the whole run would turn every later request into a 401 that the retry
    re-sends with the same dead credential."""
    mint = AsyncMock(side_effect=["first", "second"])
    with patch.object(access_token, "_get_oauth_token", mint):
        token = access_token.AccessToken(SCOPE)
        assert await token.get() == "first"

        token._minted_at = datetime.now(UTC) - access_token.TOKEN_LIFETIME
        assert await token.get() == "second"

    assert mint.await_count == 2


@pytest.mark.asyncio
async def test_the_lifetime_stays_inside_the_hour_google_gives(
    access_token: Any,
) -> None:
    assert access_token.TOKEN_LIFETIME < timedelta(hours=1)


@pytest.mark.asyncio
async def test_a_failed_mint_is_not_cached(access_token: Any) -> None:
    """A transient credential failure must not pin the run to no token at all."""
    mint = AsyncMock(side_effect=[None, "token"])
    with patch.object(access_token, "_get_oauth_token", mint):
        token = access_token.AccessToken(SCOPE)
        assert await token.get() is None
        assert await token.get() == "token"

    assert mint.await_count == 2
