from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import port_ocean.context.ocean as ocean_module
import pytest
from port_ocean.context.ocean import PortOceanContext, initialize_port_ocean_context
from port_ocean.exceptions.core import OceanAbortException

# The lister passes project["name"], and the API echoes whichever project form it was
# asked with into every resource name it returns.
PROJECT_NAME = "projects/308151239094"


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
def registry(mock_ocean_context: None) -> Any:
    """gcp_core modules read ocean.integration_config at import time, so the import has
    to follow the context fixture, as tests/gcp_core/test_audit_log.py does."""
    import gcp_core.search.agent_registry_query

    return gcp_core.search.agent_registry_query


def page(body: dict[str, Any]) -> MagicMock:
    response = MagicMock(spec=httpx.Response)
    response.json.return_value = body
    return response


def failing_page(status_code: int) -> MagicMock:
    response = MagicMock(spec=httpx.Response)
    response.raise_for_status.side_effect = httpx.HTTPStatusError(
        f"{status_code}", request=MagicMock(), response=MagicMock()
    )
    return response


def limiter(registry: Any) -> Any:
    from gcp_core.helpers.ratelimiter.fixed_window import FixedWindowLimiter

    return FixedWindowLimiter(max_rate=100, time_period=61.0)


def test_the_page_size_matches_what_the_api_will_return(registry: Any) -> None:
    """Asking for more is silently capped, so a larger value would misreport the page
    count in the logs without fetching anything extra."""
    assert registry.PAGE_SIZE == 100


async def collect(generator: Any) -> list[Any]:
    return [batch async for batch in generator]


@pytest.mark.asyncio
async def test_it_pages_until_the_token_runs_out(registry: Any) -> None:
    get = AsyncMock(
        side_effect=[
            page({"agents": [{"name": "a1"}], "nextPageToken": "t1"}),
            page({"agents": [{"name": "a2"}]}),
        ]
    )
    with (
        patch.object(registry, "_get_oauth_token", AsyncMock(return_value="token")),
        patch.object(registry.http_async_client, "get", get),
    ):
        batches = await collect(
            registry.paginated_agent_registry_query(
                PROJECT_NAME, "agents", "agents", limiter(registry)
            )
        )

    assert batches == [[{"name": "a1"}], [{"name": "a2"}]]
    assert get.await_count == 2
    first, second = get.await_args_list
    assert first.kwargs["params"] == {"pageSize": registry.PAGE_SIZE}
    assert second.kwargs["params"]["pageToken"] == "t1"


@pytest.mark.asyncio
async def test_an_empty_collection_yields_nothing_without_failing(
    registry: Any,
) -> None:
    """A project with the API enabled and no agents is a normal state, not an error."""
    with (
        patch.object(registry, "_get_oauth_token", AsyncMock(return_value="token")),
        patch.object(
            registry.http_async_client, "get", AsyncMock(return_value=page({}))
        ),
    ):
        batches = await collect(
            registry.paginated_agent_registry_query(
                PROJECT_NAME, "mcpServers", "mcpServers", limiter(registry)
            )
        )

    assert batches == []


@pytest.mark.asyncio
async def test_a_failed_page_raises_rather_than_ending_the_listing(
    registry: Any,
) -> None:
    """These kinds are inventory: swallowing the error would make the kind yield what it
    had read so far and report success, and Port deletes the rest of the project."""
    get = AsyncMock(
        side_effect=[
            page({"agents": [{"name": "a1"}], "nextPageToken": "t1"}),
            failing_page(403),
        ]
    )
    with (
        patch.object(registry, "_get_oauth_token", AsyncMock(return_value="token")),
        patch.object(registry.http_async_client, "get", get),
    ):
        with pytest.raises(httpx.HTTPStatusError):
            await collect(
                registry.paginated_agent_registry_query(
                    PROJECT_NAME, "agents", "agents", limiter(registry)
                )
            )


@pytest.mark.asyncio
async def test_it_aborts_when_no_token_can_be_obtained(registry: Any) -> None:
    with patch.object(registry, "_get_oauth_token", AsyncMock(return_value=None)):
        with pytest.raises(OceanAbortException):
            await collect(
                registry.paginated_agent_registry_query(
                    PROJECT_NAME, "agents", "agents", limiter(registry)
                )
            )


@pytest.mark.asyncio
async def test_it_reads_the_collection_global_and_under_the_given_project(
    registry: Any,
) -> None:
    get = AsyncMock(return_value=page({}))
    with (
        patch.object(registry, "_get_oauth_token", AsyncMock(return_value="token")),
        patch.object(registry.http_async_client, "get", get),
    ):
        await collect(
            registry.paginated_agent_registry_query(
                PROJECT_NAME, "mcpServers", "mcpServers", limiter(registry)
            )
        )

    assert get.await_args_list[0].args[0] == (
        f"{registry.AGENT_REGISTRY_BASE_URL}/{PROJECT_NAME}/locations/global/mcpServers"
    )
