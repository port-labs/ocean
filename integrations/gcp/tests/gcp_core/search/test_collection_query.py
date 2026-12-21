from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import port_ocean.context.ocean as ocean_module
import pytest
from port_ocean.context.ocean import PortOceanContext, initialize_port_ocean_context
from port_ocean.exceptions.core import OceanAbortException

PARENT_URL = (
    "https://agentregistry.googleapis.com/v1/projects/308151239094/locations/global"
)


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
def collection_query(mock_ocean_context: None) -> Any:
    """gcp_core modules read ocean.integration_config at import time, so the import has
    to follow the context fixture, as tests/gcp_core/test_audit_log.py does."""
    import gcp_core.search.collection_query

    return gcp_core.search.collection_query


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


def limiter() -> Any:
    # Imported here rather than at module scope: gcp_core reads ocean.integration_config
    # at import time, so the context fixture has to run first.
    from gcp_core.helpers.ratelimiter.fixed_window import FixedWindowLimiter

    return FixedWindowLimiter(max_rate=100, time_period=61.0)


async def collect(generator: Any) -> list[Any]:
    return [batch async for batch in generator]


@pytest.mark.asyncio
async def test_it_pages_until_the_token_runs_out(collection_query: Any) -> None:
    get = AsyncMock(
        side_effect=[
            page({"agents": [{"name": "a1"}], "nextPageToken": "t1"}),
            page({"agents": [{"name": "a2"}]}),
        ]
    )
    with (
        patch.object(
            collection_query.cloud_platform_token,
            "get",
            AsyncMock(return_value="token"),
        ),
        patch.object(collection_query.http_async_client, "get", get),
    ):
        batches = await collect(
            collection_query.paginated_collection_query(PARENT_URL, "agents", limiter())
        )

    assert batches == [[{"name": "a1"}], [{"name": "a2"}]]
    assert get.await_count == 2
    first, second = get.await_args_list
    assert first.kwargs["params"] == {"pageSize": collection_query.COLLECTION_PAGE_SIZE}
    assert second.kwargs["params"]["pageToken"] == "t1"


@pytest.mark.asyncio
async def test_an_empty_collection_yields_nothing_without_failing(
    collection_query: Any,
) -> None:
    """A project with the API enabled and no agents is a normal state, not an error."""
    with (
        patch.object(
            collection_query.cloud_platform_token,
            "get",
            AsyncMock(return_value="token"),
        ),
        patch.object(
            collection_query.http_async_client, "get", AsyncMock(return_value=page({}))
        ),
    ):
        batches = await collect(
            collection_query.paginated_collection_query(
                PARENT_URL, "mcpServers", limiter()
            )
        )

    assert batches == []


@pytest.mark.asyncio
async def test_a_failed_page_raises_rather_than_ending_the_listing(
    collection_query: Any,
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
        patch.object(
            collection_query.cloud_platform_token,
            "get",
            AsyncMock(return_value="token"),
        ),
        patch.object(collection_query.http_async_client, "get", get),
    ):
        with pytest.raises(httpx.HTTPStatusError):
            await collect(
                collection_query.paginated_collection_query(
                    PARENT_URL, "agents", limiter()
                )
            )


@pytest.mark.asyncio
async def test_it_aborts_when_no_token_can_be_obtained(collection_query: Any) -> None:
    with patch.object(
        collection_query.cloud_platform_token, "get", AsyncMock(return_value=None)
    ):
        with pytest.raises(OceanAbortException):
            await collect(
                collection_query.paginated_collection_query(
                    PARENT_URL, "agents", limiter()
                )
            )


@pytest.mark.asyncio
async def test_it_reads_the_collection_under_the_given_parent(
    collection_query: Any,
) -> None:
    get = AsyncMock(return_value=page({}))
    with (
        patch.object(
            collection_query.cloud_platform_token,
            "get",
            AsyncMock(return_value="token"),
        ),
        patch.object(collection_query.http_async_client, "get", get),
    ):
        await collect(
            collection_query.paginated_collection_query(
                PARENT_URL, "mcpServers", limiter()
            )
        )

    assert get.await_args_list[0].args[0] == f"{PARENT_URL}/mcpServers"


@pytest.mark.asyncio
async def test_items_are_read_from_the_key_named_when_it_differs_from_the_path(
    collection_query: Any,
) -> None:
    """Runtime revisions are listed at `runtimeRevisions` but come back under
    `reasoningEngineRuntimeRevisions`."""
    revisions = [{"name": "r/runtimeRevisions/1"}]
    with (
        patch.object(
            collection_query.cloud_platform_token,
            "get",
            AsyncMock(return_value="token"),
        ),
        patch.object(
            collection_query.http_async_client,
            "get",
            AsyncMock(
                return_value=page({"reasoningEngineRuntimeRevisions": revisions})
            ),
        ),
    ):
        batches = await collect(
            collection_query.paginated_collection_query(
                PARENT_URL,
                "runtimeRevisions",
                limiter(),
                items_key="reasoningEngineRuntimeRevisions",
            )
        )

    assert batches == [revisions]
