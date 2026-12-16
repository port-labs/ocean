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


@pytest.fixture(autouse=True)
def stub_the_token_mint() -> Generator[None, None, None]:
    with patch(
        "gcp_core.search.agent_registry_query._get_oauth_token",
        AsyncMock(return_value="t"),
    ):
        yield


def token(query_module: Any) -> Any:
    return query_module.AgentRegistryToken()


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
            query_module.paginated_agent_registry_query(
                URL, "mcpServers", token(query_module)
            )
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
                query_module.paginated_agent_registry_query(
                    URL, "mcpServers", token(query_module)
                )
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
            query_module.paginated_agent_registry_query(
                URL, "mcpServers", token(query_module)
            )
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
async def test_a_partial_skill_page_fails_the_kind(query_module: Any) -> None:
    """`unreachable` on a 200 means the page is short. These listings are an inventory
    with a delete phase behind them, so yielding it would read as a small estate and
    delete whatever the API could not return. The kind fails instead, which skips the
    delete phase and leaves the catalogue alone."""
    from port_ocean.exceptions.core import OceanAbortException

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
        pytest.raises(OceanAbortException, match="us-east1"),
    ):
        await collect(
            query_module.paginated_agent_registry_query(
                URL, "skills", token(query_module)
            )
        )


@pytest.mark.asyncio
async def test_the_token_is_reused_within_the_hour_and_re_minted_after(
    query_module: Any,
) -> None:
    """Minting costs about a second, so it cannot happen per request; Google tokens last
    an hour, so one string cannot serve a whole org resync. The holder has to do both -
    hand back the same token while it is fresh, and replace it once it is not."""
    from datetime import UTC, datetime, timedelta

    mint = AsyncMock(side_effect=["first", "second"])
    with patch("gcp_core.search.agent_registry_query._get_oauth_token", mint):
        holder = query_module.AgentRegistryToken()

        assert await holder() == "first"
        assert await holder() == "first", "re-minted a token that was still fresh"
        assert mint.await_count == 1

        holder._minted_at = datetime.now(UTC) - timedelta(minutes=51)
        assert await holder() == "second", "kept a token past the refresh window"
        assert mint.await_count == 2


@pytest.mark.asyncio
async def test_a_missing_credential_aborts_rather_than_sending_bearer_none(
    query_module: Any,
) -> None:
    """Formatting None into the header sends the literal "Bearer None", which is a 401,
    and Ocean's transport retries 401 - so the run would burn its retries on a
    credential that was never going to work."""
    from port_ocean.exceptions.core import OceanAbortException

    with (
        patch(
            "gcp_core.search.agent_registry_query._get_oauth_token",
            AsyncMock(return_value=None),
        ),
        pytest.raises(OceanAbortException),
    ):
        await query_module.AgentRegistryToken()()


@pytest.mark.asyncio
async def test_every_request_re_reads_the_token(query_module: Any) -> None:
    """The holder is read per request rather than once per fan-out, so a token that
    turns over mid-run reaches the next page instead of 401ing it."""
    seen: list[str] = []

    async def capture(*args: Any, **kwargs: Any) -> httpx.Response:
        seen.append(kwargs["headers"]["Authorization"])
        return response({"mcpServers": [], "nextPageToken": None})

    holder = query_module.AgentRegistryToken()
    with patch.object(
        query_module.http_async_client, "get", AsyncMock(side_effect=capture)
    ):
        await collect(
            query_module.paginated_agent_registry_query(URL, "mcpServers", holder)
        )
    assert seen == ["Bearer t"]


@pytest.mark.parametrize(
    "value, expected",
    [
        (None, {}),
        ("", {}),
        ("   ", {}),
        (" state=STATE_ACTIVE ", {"filter": "state=STATE_ACTIVE"}),
    ],
)
def test_a_blank_filter_is_sent_as_no_filter(
    query_module: Any, value: str | None, expected: dict[str, str]
) -> None:
    """`filter=%20` is a 400 the listers do not catch and Ocean does not retry, so a
    customer who leaves the field blank would lose the kind in every project."""
    assert query_module.CollectionQuery(filter=value).as_params() == expected


@pytest.mark.asyncio
async def test_the_rate_limiter_wraps_every_request(query_module: Any) -> None:
    """Pacing is a context manager around the request, so dropping it leaves the
    limiter constructed, resolved and inert - every other test still passes and the
    only symptom is a 429 in someone's org. Later pages count too: paging is where the
    volume is."""
    entered = 0

    class CountingLimiter:
        async def __aenter__(self) -> None:
            nonlocal entered
            entered += 1

        async def __aexit__(self, *args: Any) -> None:
            return None

    get = AsyncMock(
        side_effect=[
            response({"mcpServers": [{"name": "a/1"}], "nextPageToken": "t1"}),
            response({"mcpServers": [{"name": "a/2"}]}),
        ]
    )

    with patch.object(query_module.http_async_client, "get", get):
        await collect(
            query_module.paginated_agent_registry_query(
                URL, "mcpServers", token(query_module), rate_limiter=CountingLimiter()
            )
        )

    assert entered == 2, "every page must pass through the limiter, not just the first"
