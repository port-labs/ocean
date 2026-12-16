from typing import Any
from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
import port_ocean.context.ocean as ocean_module
from port_ocean.context.ocean import PortOceanContext, initialize_port_ocean_context


@pytest.fixture(autouse=True)
def mock_ocean_context() -> Generator[None, None, None]:
    mock_app = MagicMock()
    mock_app.config.integration.config = {"search_all_resources_per_minute_quota": 100}
    initialize_port_ocean_context(mock_app)
    yield
    ocean_module._port_ocean = PortOceanContext(None)


@pytest.fixture
def query_module(mock_ocean_context: None) -> Any:
    """gcp_core modules read ocean.integration_config at import time, so the import has
    to follow the context fixture, as tests/gcp_core/test_audit_log does."""
    import gcp_core.search.agent_registry_query

    return gcp_core.search.agent_registry_query


URL = "https://agentregistry.googleapis.com/v1/projects/p/locations/global/mcpServers"


def response(body: dict[str, Any], status: int = 200) -> httpx.Response:
    return httpx.Response(
        status_code=status, json=body, request=httpx.Request("GET", URL)
    )


async def collect(generator: Any) -> list[list[dict[str, Any]]]:
    return [batch async for batch in generator]


def test_the_collection_url_takes_the_project_name_as_given(query_module: Any) -> None:
    """The project payload carries `projects/{project}` already, and the API accepts
    both the id and the number there, so neither is parsed out."""
    assert (
        query_module.build_url(
            query_module.AGENT_REGISTRY_HOST, "projects/my-project", "skills"
        )
        == "https://agentregistry.googleapis.com/v1/projects/my-project/locations/global/skills"
    )


@pytest.mark.asyncio
async def test_pages_until_the_token_runs_out(query_module: Any) -> None:
    get = AsyncMock(
        side_effect=[
            response({"mcpServers": [{"name": "a/1"}], "nextPageToken": "t1"}),
            response({"mcpServers": [{"name": "a/2"}]}),
        ]
    )

    with patch.object(query_module.http_async_client, "get", get):
        batches = await collect(
            query_module.paginated_agent_registry_query(URL, "mcpServers", "t")
        )

    assert batches == [[{"name": "a/1"}], [{"name": "a/2"}]]
    assert get.await_args_list[0].kwargs["params"]["pageSize"] == query_module.PAGE_SIZE
    assert "pageToken" not in get.await_args_list[0].kwargs["params"]
    assert get.await_args_list[1].kwargs["params"]["pageToken"] == "t1"


@pytest.mark.asyncio
async def test_an_empty_collection_yields_nothing(query_module: Any) -> None:
    """A region returns 200 with an empty body for these collections, and so does an
    enabled project with nothing in it. Neither is an error."""
    with patch.object(
        query_module.http_async_client, "get", AsyncMock(return_value=response({}))
    ):
        assert (
            await collect(
                query_module.paginated_agent_registry_query(URL, "mcpServers", "t")
            )
            == []
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [403, 404, 500])
async def test_a_rejection_reaches_the_caller(query_module: Any, status: int) -> None:
    """The listers decide what a 403 means from `error.details[].reason`, so the
    paginator must not swallow it."""
    with (
        patch.object(
            query_module.http_async_client,
            "get",
            AsyncMock(return_value=response({"error": {"code": status}}, status)),
        ),
        pytest.raises(httpx.HTTPStatusError),
    ):
        await collect(
            query_module.paginated_agent_registry_query(URL, "mcpServers", "t")
        )


def test_the_paging_envelope_is_typed_and_the_collection_key_is_not(
    query_module: Any,
) -> None:
    """`nextPageToken` and `unreachable` are the same on every one of these collections,
    so they are declared. The collection is keyed by its own name, which differs per
    kind, so it stays an extra and is read by name - an absent one is an empty page, not
    a validation error."""
    page = query_module.CollectionPage.model_validate(
        {
            "skills": [{"name": "s/1"}],
            "nextPageToken": "t1",
            "unreachable": ["us-east1"],
        }
    )

    assert page.next_page_token == "t1"
    assert page.unreachable == ["us-east1"]
    assert page.items("skills") == [{"name": "s/1"}]
    assert page.items("mcpServers") == []

    empty = query_module.CollectionPage.model_validate({})
    assert empty.next_page_token is None
    assert empty.unreachable == []
    assert empty.items("skills") == []


@pytest.mark.asyncio
async def test_a_partial_skill_page_is_reported_and_still_yielded(
    query_module: Any,
) -> None:
    """`unreachable` on a 200 means the page is short. The generator ends either way and
    the delete phase would reconcile the difference away, so it has to be logged."""
    with (
        patch.object(
            query_module.http_async_client,
            "get",
            AsyncMock(
                return_value=response(
                    {"skills": [{"name": "s/1"}], "unreachable": ["us-east1"]}
                )
            ),
        ),
        patch.object(query_module.logger, "warning") as warning,
    ):
        batches = await collect(
            query_module.paginated_agent_registry_query(URL, "skills", "t")
        )

    assert batches == [[{"name": "s/1"}]]
    assert "us-east1" in warning.call_args.args[0]
