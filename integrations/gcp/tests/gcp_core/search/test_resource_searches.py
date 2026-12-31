import asyncio
from asyncio import BoundedSemaphore
from typing import Any
from collections.abc import Generator
from unittest.mock import AsyncMock, patch, MagicMock
import httpx
import pytest
import sys
from port_ocean.context.event import event_context
import port_ocean.context.ocean as ocean_module
from port_ocean.context.ocean import initialize_port_ocean_context, PortOceanContext
import gcp_core.clients as clients

from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE
from google.pubsub_v1.types import pubsub
from google.cloud.resourcemanager_v3.types import Project
from gcp_core.overrides import (
    ProtoConfig,
)


async def mock_subscription_pages(
    *args: Any, **kwargs: Any
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    yield [{"name": "subscription_1"}, {"name": "subscription_2"}]  # First page
    yield [{"name": "subscription_3"}, {"name": "subscription_4"}]  # Second page


@pytest.fixture(autouse=True)
def mock_ocean_context() -> Generator[None, None, None]:
    """Fixture to initialize the PortOcean context."""
    mock_app = MagicMock()
    mock_app.config.integration.config = {"search_all_resources_per_minute_quota": 100}
    mock_app.cache_provider = AsyncMock()
    mock_app.cache_provider.get.return_value = None
    initialize_port_ocean_context(mock_app)

    yield

    # Reset the context after each test to allow subsequent tests to initialize it
    ocean_module._port_ocean = PortOceanContext(None)


@pytest.fixture(autouse=True)
def clean_module_cache() -> Generator[None, None, None]:
    """Remove resource_searches from module cache to ensure fresh imports and clean patching."""
    # Remove the module before test if it exists
    module_name = "gcp_core.search.resource_searches"
    cached_module = sys.modules.pop(module_name, None)

    yield

    # Restore or remove after test
    if cached_module is not None:
        sys.modules[module_name] = cached_module
    else:
        sys.modules.pop(module_name, None)


@pytest.fixture(autouse=True)
def mock_shared_clients(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pre-populate singleton client slots so lazy-init getters return mocks."""
    default_mock = AsyncMock()
    for name in (
        "AssetServiceAsyncClient",
        "ProjectsAsyncClient",
        "FoldersAsyncClient",
        "OrganizationsAsyncClient",
        "PublisherAsyncClient",
        "SubscriberAsyncClient",
        "CloudQuotasAsyncClient",
    ):
        monkeypatch.setitem(clients._instances, name, default_mock)


@pytest.fixture(autouse=True)
def _preload_modules(mock_ocean_context: None, mock_shared_clients: None) -> None:
    """Pre-import submodules so @patch can resolve dotted paths in Python 3.13+."""
    import gcp_core.utils  # noqa: F401
    import gcp_core.search.resource_searches  # noqa: F401
    import gcp_core.search.paginated_query  # noqa: F401


@pytest.fixture
def integration_config_mock() -> Generator[Any, Any, Any]:
    """Fixture to mock integration configuration."""
    with patch(
        "port_ocean.context.ocean.PortOceanContext.integration_config",
        new_callable=MagicMock,
    ) as mock:
        yield mock


@pytest.mark.asyncio
@patch("gcp_core.search.paginated_query.paginated_query", new=mock_subscription_pages)
async def test_list_all_subscriptions_per_project(integration_config_mock: Any) -> None:
    # Arrange
    from gcp_core.search.resource_searches import list_all_subscriptions_per_project

    expected_subscriptions = [
        {"__project": {"name": "project_name"}, "name": "subscription_1"},
        {"__project": {"name": "project_name"}, "name": "subscription_2"},
        {"__project": {"name": "project_name"}, "name": "subscription_3"},
        {"__project": {"name": "project_name"}, "name": "subscription_4"},
    ]
    mock_project = {"name": "project_name"}

    # Act
    actual_subscriptions = []
    async for file in list_all_subscriptions_per_project(mock_project):
        actual_subscriptions.extend(file)

    # Assert
    assert len(actual_subscriptions) == 4
    assert actual_subscriptions == expected_subscriptions


@pytest.mark.asyncio
@patch("gcp_core.utils.get_current_resource_config")
async def test_get_single_subscription(
    get_current_resource_config_mock: MagicMock, monkeypatch: Any
) -> None:
    # Arrange
    mock_subscriber = AsyncMock()
    mock_subscriber.get_subscription = AsyncMock(
        return_value=pubsub.Subscription({"name": "subscription_name"})
    )
    monkeypatch.setitem(clients._instances, "SubscriberAsyncClient", mock_subscriber)

    # Mock the resource config
    mock_resource_config = MagicMock()
    mock_resource_config.selector = MagicMock(preserve_api_response_case_style=False)
    get_current_resource_config_mock.return_value = mock_resource_config

    from gcp_core.search.resource_searches import get_single_subscription

    expected_subscription = {
        "ack_deadline_seconds": 0,
        "detached": False,
        "enable_exactly_once_delivery": False,
        "enable_message_ordering": False,
        "filter": "",
        "labels": {},
        "message_transforms": [],
        "name": "subscription_name",
        "retain_acked_messages": False,
        "state": 0,
        "tags": {},
        "topic": "",
    }

    # Act within event context
    async with event_context("test_event"):
        config = ProtoConfig(
            preserving_proto_field_name=mock_resource_config.selector.preserve_api_response_case_style
        )
        actual_subscription = await get_single_subscription("subscription_name", config)

    # Assert
    assert actual_subscription == expected_subscription


@pytest.mark.asyncio
@patch("gcp_core.utils.get_current_resource_config")
async def test_feed_to_resource(
    get_current_resource_config_mock: MagicMock,
    monkeypatch: Any,
) -> None:
    # Arrange
    mock_projects_client = AsyncMock()
    mock_projects_client.get_project = AsyncMock(
        return_value=Project({"name": "project_name"})
    )
    monkeypatch.setitem(clients._instances, "ProjectsAsyncClient", mock_projects_client)

    mock_publisher_client = AsyncMock()
    mock_publisher_client.get_topic = AsyncMock(
        return_value=pubsub.Topic({"name": "topic_name"})
    )
    monkeypatch.setitem(
        clients._instances, "PublisherAsyncClient", mock_publisher_client
    )

    # Mock the resource config
    mock_resource_config = MagicMock()
    mock_resource_config.selector = MagicMock(preserve_api_response_case_style=False)
    get_current_resource_config_mock.return_value = mock_resource_config

    from gcp_core.feed_event import FeedEvent
    from gcp_core.search.resource_searches import feed_event_to_resource

    # Mock resolve_request_controllers
    mock_rate_limiter = AsyncMock()

    mock_asset_name = "projects/project_name/topics/topic_name"
    mock_asset_type = "pubsub.googleapis.com/Topic"
    mock_asset_project_name = "project_name"
    mock_feed_event = FeedEvent.model_validate(
        {
            "asset": {
                "name": mock_asset_name,
                "assetType": mock_asset_type,
            },
        }
    )

    expected_resource = {
        "__project": {
            "display_name": "",
            "etag": "",
            "labels": {},
            "name": "project_name",
            "parent": "",
            "project_id": "",
            "state": 0,
        },
        "kms_key_name": "",
        "labels": {},
        "message_transforms": [],
        "name": "topic_name",
        "satisfies_pzs": False,
        "state": 0,
        "tags": {},
    }

    # Act within event context
    async with event_context("test_event"):
        config = ProtoConfig(
            preserving_proto_field_name=mock_resource_config.selector.preserve_api_response_case_style
        )
        actual_resource = await feed_event_to_resource(
            asset_type=mock_asset_type,
            asset_name=mock_asset_name,
            project_rate_limiter=mock_rate_limiter,
            project_id=mock_asset_project_name,
            feed_event=mock_feed_event,
            config=config,
            project_semaphore=AsyncMock(),
        )

    # Assert
    assert actual_resource == expected_resource


@pytest.mark.asyncio
@patch("gcp_core.utils.get_current_resource_config")
async def test_feed_to_resource_reads_a_delete_from_the_prior_asset(
    get_current_resource_config_mock: MagicMock,
    monkeypatch: Any,
) -> None:
    """A delete carries the resource only on priorAsset: the live asset is already gone."""
    from gcp_core.feed_event import FeedEvent
    from gcp_core.search.resource_searches import feed_event_to_resource

    mock_projects_client = AsyncMock()
    mock_projects_client.get_project = AsyncMock(
        return_value=Project({"name": "project_name"})
    )
    monkeypatch.setitem(clients._instances, "ProjectsAsyncClient", mock_projects_client)

    mock_resource_config = MagicMock()
    mock_resource_config.selector = MagicMock(preserve_api_response_case_style=False)
    get_current_resource_config_mock.return_value = mock_resource_config

    feed_event = FeedEvent.model_validate(
        {
            "asset": {
                "name": "//compute.googleapis.com/projects/p/instances/gone",
                "assetType": "compute.googleapis.com/Instance",
            },
            "priorAsset": {
                "name": "//compute.googleapis.com/projects/p/instances/gone",
                "assetType": "compute.googleapis.com/Instance",
                "resource": {"data": {"name": "gone", "status": "TERMINATED"}},
            },
            "deleted": True,
        }
    )

    async with event_context("test_event"):
        resource = await feed_event_to_resource(
            asset_type="compute.googleapis.com/Instance",
            asset_name="//compute.googleapis.com/projects/p/instances/gone",
            project_id="project_name",
            feed_event=feed_event,
            project_rate_limiter=AsyncMock(),
            project_semaphore=AsyncMock(),
            config=ProtoConfig(preserving_proto_field_name=False),
        )

    assert resource["name"] == "gone"
    assert resource["status"] == "TERMINATED"
    assert resource["__project"]["name"] == "project_name"


@pytest.mark.asyncio
@patch("gcp_core.utils.get_current_resource_config")
async def test_preserve_case_style_combined(
    get_current_resource_config_mock: MagicMock, monkeypatch: Any
) -> None:
    # Arrange
    mock_subscriber = AsyncMock()
    mock_subscriber.get_subscription = AsyncMock(
        return_value=pubsub.Subscription(
            {
                "name": "subscription_name",
                "topic": "projects/project_name/topics/topic_name",
                "ack_deadline_seconds": 0,
                "retain_acked_messages": False,
                "labels": {},
                "enable_message_ordering": False,
                "filter": "",
                "detached": False,
                "enable_exactly_once_delivery": False,
                "state": 0,
            }
        )
    )
    monkeypatch.setitem(clients._instances, "SubscriberAsyncClient", mock_subscriber)

    # Mock the resource config with preserve_api_response_case_style set to True
    mock_resource_config_true = MagicMock()
    mock_resource_config_true.selector = MagicMock(
        preserve_api_response_case_style=True
    )
    get_current_resource_config_mock.return_value = mock_resource_config_true

    from gcp_core.search.resource_searches import get_single_subscription

    expected_subscription_true = {
        "ackDeadlineSeconds": 0,
        "detached": False,
        "enableExactlyOnceDelivery": False,
        "enableMessageOrdering": False,
        "filter": "",
        "labels": {},
        "messageTransforms": [],
        "name": "subscription_name",
        "retainAckedMessages": False,
        "state": 0,
        "tags": {},
        "topic": "projects/project_name/topics/topic_name",
    }

    # Act within event context for preserve_case_style = True
    async with event_context("test_event"):
        config = ProtoConfig(
            preserving_proto_field_name=mock_resource_config_true.selector.preserve_api_response_case_style
        )
        actual_subscription_true = await get_single_subscription(
            "subscription_name", config
        )

    # Assert for preserve_case_style = True
    assert actual_subscription_true == expected_subscription_true

    # Mock for preserve_case_style = False
    mock_resource_config_false = MagicMock()
    mock_resource_config_false.selector = MagicMock(
        preserve_api_response_case_style=False
    )
    get_current_resource_config_mock.return_value = mock_resource_config_false

    expected_subscription_false = {
        "ack_deadline_seconds": 0,
        "detached": False,
        "enable_exactly_once_delivery": False,
        "enable_message_ordering": False,
        "filter": "",
        "labels": {},
        "message_transforms": [],
        "name": "subscription_name",
        "retain_acked_messages": False,
        "state": 0,
        "tags": {},
        "topic": "projects/project_name/topics/topic_name",
    }

    # Act within event context for preserve_case_style = False
    async with event_context("test_event"):
        config = ProtoConfig(
            preserving_proto_field_name=mock_resource_config_false.selector.preserve_api_response_case_style
        )
        actual_subscription_false = await get_single_subscription(
            "subscription_name", config
        )

    # Assert for preserve_case_style = False
    assert actual_subscription_false == expected_subscription_false


@pytest.mark.asyncio
async def test_search_all_resources_in_project_skips_malformed_asset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    A single asset missing `versioned_resources`/`versionedResources` (e.g. a BigQuery
    Table asset from the Cloud Asset API) should be skipped with a warning, not abort
    the whole page/project.
    """
    from gcp_core.search import resource_searches

    valid_asset = {
        "name": "//bigquery.googleapis.com/projects/p/datasets/d/tables/good",
        "versioned_resources": [{"version": 1, "resource": {"foo": "bar"}}],
    }
    malformed_asset = {
        "name": "//bigquery.googleapis.com/projects/p/datasets/d/tables/bad",
    }

    # Bypass protobuf conversion since we're supplying plain dicts directly.
    monkeypatch.setattr(
        resource_searches, "parse_protobuf_messages", lambda results: results
    )

    async def fake_paginated_query(
        client: Any,
        method: str,
        request: dict[str, Any],
        parse_fn: Any,
        rate_limiter: Any = None,
        timeout: Any = None,
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        response = MagicMock()
        response.results = [valid_asset, malformed_asset]
        yield parse_fn(response)

    monkeypatch.setattr(resource_searches, "paginated_query", fake_paginated_query)

    project = {"name": "projects/123"}
    semaphore = BoundedSemaphore(1)

    # Act
    results: list[Any] = []
    async for batch in resource_searches.search_all_resources_in_project(
        project, "bigquery.googleapis.com/Table", semaphore
    ):
        results.extend(batch)

    # Assert: only the valid asset is returned, the malformed one is skipped
    assert len(results) == 1
    assert results[0]["foo"] == "bar"
    assert results[0]["__project"] == project


@pytest.mark.asyncio
async def test_search_all_resources_in_project_reraises_unexpected_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    An unexpected error while searching a single project (beyond PermissionDenied/NotFound)
    must NOT be silently swallowed: it should propagate out of
    `search_all_resources_in_project` so the kind's resync is correctly reported as
    failed (Ocean then skips the delete phase, avoiding deletion of entities that
    still exist but simply failed to be fetched this run). Isolating this from
    sibling projects is handled one level up, in `iterate_per_project`.
    """
    from gcp_core.search import resource_searches

    async def fake_paginated_query(
        *args: Any, **kwargs: Any
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        raise ValueError("boom")
        yield  # pragma: no cover - unreachable, keeps this an async generator

    monkeypatch.setattr(resource_searches, "paginated_query", fake_paginated_query)

    project = {"name": "projects/456"}
    semaphore = BoundedSemaphore(1)

    # Act / Assert
    with pytest.raises(ValueError, match="boom"):
        async for _ in resource_searches.search_all_resources_in_project(
            project, "bigquery.googleapis.com/Table", semaphore
        ):
            pass


@pytest.mark.asyncio
async def test_search_all_iam_policies_per_project_request_and_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    `asset_types` is a repeated request field, so every mapped type goes out in one search
    rather than one search per type. The request carries only `scope` and `asset_types` when
    no `policyQuery` is set (no `read_mask`, which belongs to searchAllResources), and the yielded item is the raw
    IamPolicySearchResult: `policy` left intact for the mapping's `itemsToParse` to expand,
    and no `__project` enrichment since the payload already carries `project`.
    """
    from gcp_core.search import resource_searches

    policy_result = {
        "resource": "//iam.googleapis.com/projects/p/serviceAccounts/a@p.iam.gserviceaccount.com",
        "asset_type": "iam.googleapis.com/ServiceAccount",
        "project": "projects/385573848890",
        "policy": {"bindings": [{"role": "roles/viewer", "members": ["user:a@b.com"]}]},
    }
    captured: dict[str, Any] = {}

    monkeypatch.setattr(
        resource_searches, "parse_protobuf_messages", lambda results: results
    )

    async def fake_paginated_query(
        client: Any,
        method: str,
        request: dict[str, Any],
        parse_fn: Any,
        rate_limiter: Any = None,
        timeout: Any = None,
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        captured["method"] = method
        captured["request"] = request
        response = MagicMock()
        response.results = [policy_result]
        yield parse_fn(response)

    monkeypatch.setattr(resource_searches, "paginated_query", fake_paginated_query)

    results: list[Any] = []
    async for batch in resource_searches.search_all_iam_policies_per_project(
        {"name": "projects/123"},
        ["iam.googleapis.com/ServiceAccount", "storage.googleapis.com/Bucket"],
        BoundedSemaphore(1),
    ):
        results.extend(batch)

    assert captured["method"] == "search_all_iam_policies"
    assert captured["request"] == {
        "scope": "projects/123",
        "asset_types": [
            "iam.googleapis.com/ServiceAccount",
            "storage.googleapis.com/Bucket",
        ],
    }
    assert results == [policy_result]
    assert "__project" not in results[0]
    assert results[0]["policy"]["bindings"]


@pytest.mark.asyncio
async def test_search_all_iam_policies_per_project_passes_policy_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`policyQuery` is forwarded as the request's `query`."""
    from gcp_core.search import resource_searches

    captured: dict[str, Any] = {}

    monkeypatch.setattr(
        resource_searches, "parse_protobuf_messages", lambda results: results
    )

    async def fake_paginated_query(
        client: Any,
        method: str,
        request: dict[str, Any],
        parse_fn: Any,
        rate_limiter: Any = None,
        timeout: Any = None,
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        captured["request"] = request
        response = MagicMock()
        response.results = []
        yield parse_fn(response)

    monkeypatch.setattr(resource_searches, "paginated_query", fake_paginated_query)

    async for _ in resource_searches.search_all_iam_policies_per_project(
        {"name": "projects/123"},
        ["iam.googleapis.com/ServiceAccount"],
        BoundedSemaphore(1),
        policy_query="memberTypes:serviceAccount",
    ):
        pass

    assert captured["request"]["query"] == "memberTypes:serviceAccount"


@pytest.mark.asyncio
async def test_search_all_iam_policies_per_project_propagates_permission_denied(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    `PermissionDenied` must propagate, unlike on `search_all_resources_in_project` which
    swallows it. Grant entities drive deletion in Port: an empty yield with an empty error
    list makes Ocean reconcile away every grant it holds for the project and still report
    the resync successful. Propagating fails the kind so the integration state reflects the error.
    """
    from google.api_core.exceptions import PermissionDenied

    from gcp_core.search import resource_searches

    async def fake_paginated_query(
        *args: Any, **kwargs: Any
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        raise PermissionDenied("missing cloudasset.assets.searchAllIamPolicies")
        yield  # pragma: no cover - unreachable, keeps this an async generator

    monkeypatch.setattr(resource_searches, "paginated_query", fake_paginated_query)

    with pytest.raises(PermissionDenied):
        async for _ in resource_searches.search_all_iam_policies_per_project(
            {"name": "projects/123"},
            ["iam.googleapis.com/ServiceAccount"],
            BoundedSemaphore(1),
        ):
            pass


@pytest.mark.asyncio
async def test_the_agent_registry_listing_stamps_the_project_on_every_item(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.search import resource_searches

    async def fake_pages(*args: Any, **kwargs: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        yield [{"name": "agents/one"}, {"name": "agents/two"}]
        yield [{"name": "agents/three"}]

    monkeypatch.setattr(resource_searches, "paginated_collection_query", fake_pages)

    project = {"name": "projects/308151239094", "project_id": "external-a2a-agents"}
    items: list[Any] = []
    async for batch in resource_searches.list_all_registry_agents_per_project(
        project,
        locations=["global"],
        asset_type="gcpRegistryAgent",
    ):
        items.extend(batch)

    assert len(items) == 3
    assert all(item["__project"] is project for item in items)


@pytest.mark.asyncio
async def test_the_agent_registry_listing_asks_by_the_project_resource_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.search import resource_searches

    asked: dict[str, Any] = {}

    async def fake_pages(
        parent_url: str,
        collection: str,
        listing_filter: str | None = None,
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        asked["parent_url"] = parent_url
        asked["collection"] = collection
        asked["filter"] = listing_filter
        yield []

    monkeypatch.setattr(resource_searches, "paginated_collection_query", fake_pages)

    project = {"name": "projects/308151239094", "project_id": "external-a2a-agents"}
    async for _ in resource_searches.list_all_mcp_servers_per_project(
        project,
        locations=["global"],
        listing_filter='displayName!="x"',
        asset_type="gcpMcpServer",
    ):
        pass

    assert asked["parent_url"] == (
        "https://agentregistry.googleapis.com/v1/projects/308151239094/locations/global"
    )
    assert asked["collection"] == "mcpServers"
    assert asked["filter"] == 'displayName!="x"'


@pytest.mark.asyncio
async def test_the_agent_registry_listing_lets_a_failure_through(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.search import resource_searches

    async def failing_pages(*args: Any, **kwargs: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        yield [{"name": "agents/one"}]
        raise PermissionError("caller lacks agentregistry.agents.list")

    monkeypatch.setattr(resource_searches, "paginated_collection_query", failing_pages)

    with pytest.raises(PermissionError):
        async for _ in resource_searches.list_all_registry_agents_per_project(
            {"name": "projects/1"},
            locations=["global"],
            asset_type="x",
        ):
            pass


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "lister",
    ["list_all_registry_agents_per_project", "list_all_mcp_servers_per_project"],
)
async def test_each_registry_location_is_read_from_the_host_that_serves_it(
    monkeypatch: pytest.MonkeyPatch, lister: str
) -> None:
    from gcp_core.search import resource_searches

    asked: list[str] = []

    async def pages(parent_url: str, *args: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        asked.append(parent_url)
        yield [{"name": parent_url}]

    monkeypatch.setattr(resource_searches, "paginated_collection_query", pages)
    listed = [
        item
        async for batch in getattr(resource_searches, lister)(
            {"name": "projects/1"},
            locations=["global", "us", "us-east1"],
        )
        for item in batch
    ]

    assert asked == [
        "https://agentregistry.googleapis.com/v1/projects/1/locations/global",
        "https://agentregistry.us.rep.googleapis.com/v1/projects/1/locations/us",
        "https://agentregistry.us-east1.rep.googleapis.com/v1/projects/1/locations/us-east1",
    ]
    assert len(listed) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "location", ["evil.example.com/", "a.evil.example.com?x=", "us-east1\n", ""]
)
async def test_a_location_that_would_change_the_host_is_never_requested(
    monkeypatch: pytest.MonkeyPatch, location: str
) -> None:
    from gcp_core.search import resource_searches
    from port_ocean.exceptions.core import OceanAbortException

    query = MagicMock()
    monkeypatch.setattr(resource_searches, "paginated_collection_query", query)

    with pytest.raises(OceanAbortException, match="not a Google Cloud location"):
        async for _ in resource_searches.list_all_registry_agents_per_project(
            {"name": "projects/1"}, locations=[location]
        ):
            pass
    query.assert_not_called()


def _forbidden(reason: str) -> Any:
    body = {
        "error": {
            "code": 403,
            "status": "PERMISSION_DENIED",
            "details": [
                {
                    "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                    "reason": reason,
                    "metadata": {"service": "agentregistry.googleapis.com"},
                }
            ],
        }
    }
    request = httpx.Request("GET", "https://agentregistry.googleapis.com/v1/x")
    return httpx.HTTPStatusError(
        "403", request=request, response=httpx.Response(403, json=body, request=request)
    )


@pytest.mark.asyncio
async def test_a_project_without_the_registry_api_is_skipped_not_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.search import resource_searches

    async def disabled(*args: Any, **kwargs: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        raise _forbidden("SERVICE_DISABLED")
        yield []

    monkeypatch.setattr(resource_searches, "paginated_collection_query", disabled)

    batches = [
        batch
        async for batch in resource_searches.list_all_mcp_servers_per_project(
            {"name": "projects/1"},
            locations=["global"],
            asset_type="gcpMcpServer",
        )
    ]
    assert batches == []


@pytest.mark.asyncio
async def test_a_project_with_billing_disabled_raises_rather_than_reading_as_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.search import resource_searches

    async def unbilled(*args: Any, **kwargs: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        raise _forbidden("BILLING_DISABLED")
        yield []

    monkeypatch.setattr(resource_searches, "paginated_collection_query", unbilled)

    with pytest.raises(httpx.HTTPStatusError):
        async for _ in resource_searches.list_all_mcp_servers_per_project(
            {"name": "projects/1"},
            locations=["global"],
            asset_type="gcpMcpServer",
        ):
            pass


@pytest.mark.asyncio
async def test_a_blocked_location_is_reported_as_a_location_not_a_permission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.errors import UnreachableLocationError
    from gcp_core.search import resource_searches

    async def blocked(*args: Any, **kwargs: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        raise _forbidden("LOCATION_POLICY_VIOLATED")
        yield []

    monkeypatch.setattr(resource_searches, "paginated_collection_query", blocked)

    with pytest.raises(UnreachableLocationError, match="me-central2"):
        async for _ in resource_searches.list_all_agent_skills_per_project(
            {"name": "projects/1"}, locations=["me-central2"]
        ):
            pass


@pytest.mark.asyncio
async def test_a_project_refusing_the_listing_still_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.errors import MissingPermissionError
    from gcp_core.overrides import GCPRegistryAgentResourceConfig
    from gcp_core.search import resource_searches

    async def denied(*args: Any, **kwargs: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        raise _forbidden("IAM_PERMISSION_DENIED")
        yield []

    monkeypatch.setattr(resource_searches, "paginated_collection_query", denied)
    monkeypatch.setattr(
        resource_searches,
        "get_current_resource_config",
        lambda: GCPRegistryAgentResourceConfig,
    )

    with pytest.raises(
        MissingPermissionError, match="agentregistry.agents.list on project projects/1"
    ):
        async for _ in resource_searches.list_all_registry_agents_per_project(
            {"name": "projects/1"},
            locations=["global"],
            asset_type="gcpRegistryAgent",
        ):
            pass


SESSION_PROJECT = {"name": "projects/308151239094", "project_id": "external-a2a-agents"}
ENGINES = "projects/308151239094/locations"


async def _sessions(
    monkeypatch: pytest.MonkeyPatch, engines: Any, pages: Any
) -> list[Any]:
    from gcp_core.search import resource_searches

    monkeypatch.setattr(resource_searches, "list_asset_names_in_project", engines)
    monkeypatch.setattr(resource_searches, "paginated_collection_query", pages)
    return [
        session
        async for batch in resource_searches.list_all_agent_sessions_per_project(
            SESSION_PROJECT, asset_type="gcpAgentSession"
        )
        for session in batch
    ]


def _engines(*names: str) -> AsyncMock:
    return AsyncMock(
        return_value=[
            {"name": f"//aiplatform.googleapis.com/{name}", "aliases": []}
            for name in names
        ]
    )


@pytest.mark.asyncio
async def test_sessions_are_read_from_the_host_of_their_engines_location(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    regional = f"{ENGINES}/us-east1/reasoningEngines/1"
    worldwide = f"{ENGINES}/global/reasoningEngines/2"
    asked: list[str] = []

    async def pages(
        parent_url: str, collection: str, *args: Any
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        asked.append(f"{parent_url}/{collection}")
        yield [{"name": "s"}]

    sessions = await _sessions(monkeypatch, _engines(regional, worldwide), pages)

    assert asked == [
        f"https://us-east1-aiplatform.googleapis.com/v1beta1/{regional}/sessions",
        f"https://aiplatform.googleapis.com/v1beta1/{worldwide}/sessions",
    ]
    assert [session["__engine"]["name"] for session in sessions] == [
        regional,
        worldwide,
    ]
    assert all(session["__project"] is SESSION_PROJECT for session in sessions)


@pytest.mark.asyncio
async def test_a_refused_engine_listing_raises_rather_than_reading_as_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from google.api_core.exceptions import PermissionDenied

    with pytest.raises(PermissionDenied):
        await _sessions(
            monkeypatch, AsyncMock(side_effect=PermissionDenied("no")), MagicMock()
        )


@pytest.mark.asyncio
async def test_a_deleted_project_holds_no_sessions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from google.api_core.exceptions import NotFound

    sessions = await _sessions(
        monkeypatch, AsyncMock(side_effect=NotFound("gone")), MagicMock()
    )
    assert sessions == []


@pytest.mark.asyncio
async def test_a_refused_session_listing_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.errors import MissingPermissionError
    from gcp_core.overrides import GCPAgentSessionResourceConfig
    from gcp_core.search import resource_searches

    async def denied(*args: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        raise _forbidden("IAM_PERMISSION_DENIED")
        yield []

    monkeypatch.setattr(
        resource_searches,
        "get_current_resource_config",
        lambda: GCPAgentSessionResourceConfig,
    )
    with pytest.raises(MissingPermissionError, match="aiplatform.sessions.list"):
        await _sessions(
            monkeypatch, _engines(f"{ENGINES}/us-east1/reasoningEngines/1"), denied
        )


@pytest.mark.asyncio
async def test_an_engine_deleted_mid_resync_does_not_stop_the_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def pages(parent_url: str, *args: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        if parent_url.endswith("/gone"):
            request = httpx.Request("GET", parent_url)
            raise httpx.HTTPStatusError(
                "404", request=request, response=httpx.Response(404, request=request)
            )
        yield [{"name": "s"}]

    sessions = await _sessions(
        monkeypatch,
        _engines(
            f"{ENGINES}/us-east1/reasoningEngines/gone",
            f"{ENGINES}/us-east1/reasoningEngines/1",
        ),
        pages,
    )
    assert [session["name"] for session in sessions] == ["s"]


@pytest.mark.asyncio
async def test_skills_are_read_from_every_named_location(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.search import resource_searches

    asked: list[str] = []

    async def pages(
        parent_url: str, collection: str, *args: Any
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        asked.append(f"{parent_url}/{collection}")
        yield [{"name": "s"}]

    monkeypatch.setattr(resource_searches, "paginated_collection_query", pages)
    skills = [
        skill
        async for batch in resource_searches.list_all_agent_skills_per_project(
            SESSION_PROJECT,
            locations=["global", "us-central1"],
        )
        for skill in batch
    ]

    assert asked == [
        f"https://aiplatform.googleapis.com/v1beta1/{ENGINES}/global/skills",
        f"https://us-central1-aiplatform.googleapis.com/v1beta1/{ENGINES}/us-central1/skills",
    ]
    assert [skill["__project"] for skill in skills] == [SESSION_PROJECT] * 2


@pytest.mark.asyncio
async def test_policies_are_read_from_every_named_location(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.search import resource_searches

    asked: list[str] = []

    async def pages(
        parent_url: str, collection: str, *args: Any
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        asked.append(f"{parent_url}/{collection}")
        yield [{"name": "p"}]

    monkeypatch.setattr(resource_searches, "paginated_collection_query", pages)
    policies = [
        policy
        async for batch in resource_searches.list_all_agent_policies_per_project(
            SESSION_PROJECT,
            locations=["global", "us-east1"],
        )
        for policy in batch
    ]

    assert asked == [
        f"https://aiplatform.googleapis.com/v1beta1/{ENGINES}/global/semanticGovernancePolicies",
        f"https://us-east1-aiplatform.googleapis.com/v1beta1/{ENGINES}/us-east1/semanticGovernancePolicies",
    ]
    assert [policy["__project"] for policy in policies] == [SESSION_PROJECT] * 2


async def _tasks(monkeypatch: pytest.MonkeyPatch, pages: Any) -> list[Any]:
    from gcp_core.search import resource_searches

    monkeypatch.setattr(
        resource_searches,
        "list_asset_names_in_project",
        _engines(f"{ENGINES}/global/agents/a1", f"{ENGINES}/global/agents/a2"),
    )
    monkeypatch.setattr(resource_searches, "paginated_collection_query", pages)
    return [
        task
        async for batch in resource_searches.list_all_agent_tasks_per_project(
            SESSION_PROJECT, listing_filter="status=WORKING"
        )
        for task in batch
    ]


@pytest.mark.asyncio
async def test_tasks_are_read_under_each_vertex_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[str] = []

    async def pages(
        parent_url: str, collection: str, listing_filter: str | None
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        asked.append(f"{parent_url}/{collection}?{listing_filter}")
        yield [{"name": "t"}]

    tasks = await _tasks(monkeypatch, pages)

    assert asked == [
        f"https://aiplatform.googleapis.com/v1beta1/{ENGINES}/global/agents/a1/tasks?status=WORKING",
        f"https://aiplatform.googleapis.com/v1beta1/{ENGINES}/global/agents/a2/tasks?status=WORKING",
    ]
    assert [task["__project"] for task in tasks] == [SESSION_PROJECT] * 2


@pytest.mark.asyncio
async def test_a_refused_task_listing_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.errors import MissingPermissionError
    from gcp_core.overrides import GCPAgentTaskResourceConfig
    from gcp_core.search import resource_searches

    async def denied(*args: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        raise _forbidden("IAM_PERMISSION_DENIED")
        yield []

    monkeypatch.setattr(
        resource_searches,
        "get_current_resource_config",
        lambda: GCPAgentTaskResourceConfig,
    )
    with pytest.raises(MissingPermissionError, match="aiplatform.tasks.list"):
        await _tasks(monkeypatch, denied)


@pytest.mark.asyncio
async def test_a_region_without_skills_raises_rather_than_reading_as_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.search import resource_searches

    async def unavailable(*args: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        request = httpx.Request("GET", "https://us-east1-aiplatform.googleapis.com")
        raise httpx.HTTPStatusError(
            "503", request=request, response=httpx.Response(503, request=request)
        )
        yield []

    monkeypatch.setattr(resource_searches, "paginated_collection_query", unavailable)
    with pytest.raises(httpx.HTTPStatusError):
        async for _ in resource_searches.list_all_agent_skills_per_project(
            SESSION_PROJECT, locations=["us-east1"]
        ):
            pass


@pytest.mark.asyncio
async def test_environments_name_their_engine_and_leave_connection_info_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.search import resource_searches

    engine = f"{ENGINES}/us-east1/reasoningEngines/1"
    asked: list[str] = []

    async def pages(
        parent_url: str, collection: str, listing_filter: str | None
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        asked.append(f"{parent_url}/{collection}?{listing_filter}")
        yield [
            {"name": "shell", "connectionInfo": {"routingToken": "secret"}},
            {"name": "code"},
        ]

    monkeypatch.setattr(
        resource_searches, "list_asset_names_in_project", _engines(engine)
    )
    monkeypatch.setattr(resource_searches, "paginated_collection_query", pages)
    environments = [
        environment
        async for batch in resource_searches.list_all_agent_environments_per_project(
            SESSION_PROJECT, listing_filter="state=x"
        )
        for environment in batch
    ]

    assert asked == [
        f"https://us-east1-aiplatform.googleapis.com/v1beta1/{engine}/sandboxEnvironments?state=x"
    ]
    stamps = {"__project": SESSION_PROJECT, "__engine": {"name": engine}}
    assert environments == [{"name": "shell", **stamps}, {"name": "code", **stamps}]


@pytest.mark.asyncio
async def test_engines_are_read_side_by_side(monkeypatch: pytest.MonkeyPatch) -> None:
    both_started = asyncio.Barrier(2)

    async def pages(*args: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        await asyncio.wait_for(both_started.wait(), timeout=1)
        yield [{"name": "s"}]

    sessions = await _sessions(
        monkeypatch,
        _engines(
            f"{ENGINES}/us-east1/reasoningEngines/1",
            f"{ENGINES}/us-east1/reasoningEngines/2",
        ),
        pages,
    )
    assert len(sessions) == 2


@pytest.mark.asyncio
async def test_one_refused_engine_among_several_still_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.errors import MissingPermissionError
    from gcp_core.overrides import GCPAgentSessionResourceConfig
    from gcp_core.search import resource_searches

    async def pages(parent_url: str, *args: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        if parent_url.endswith("/2"):
            raise _forbidden("IAM_PERMISSION_DENIED")
        yield [{"name": "s"}]

    monkeypatch.setattr(
        resource_searches,
        "get_current_resource_config",
        lambda: GCPAgentSessionResourceConfig,
    )
    with pytest.raises(MissingPermissionError):
        await _sessions(
            monkeypatch,
            _engines(
                *(f"{ENGINES}/us-east1/reasoningEngines/{number}" for number in "123")
            ),
            pages,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("names", [(f"{ENGINES}/us-east1/reasoningEngines/1",), ()])
async def test_the_engine_listing_is_shared_by_the_kinds_that_need_it(
    monkeypatch: pytest.MonkeyPatch, names: tuple[str, ...]
) -> None:
    from gcp_core.search import resource_searches

    stored: dict[str, Any] = {}
    cache = ocean_module.ocean.app.cache_provider
    monkeypatch.setattr(cache, "get", AsyncMock(side_effect=stored.get))
    monkeypatch.setattr(cache, "set", AsyncMock(side_effect=stored.__setitem__))

    async def pages(*args: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        yield [{"name": "item"}]

    engines = _engines(*names)
    monkeypatch.setattr(resource_searches, "list_asset_names_in_project", engines)
    monkeypatch.setattr(resource_searches, "paginated_collection_query", pages)
    for lister in (
        resource_searches.list_all_agent_sessions_per_project,
        resource_searches.list_all_agent_environments_per_project,
    ):
        listed = [item async for batch in lister(SESSION_PROJECT) for item in batch]
        assert len(listed) == len(names)

    assert engines.await_count == 1


@pytest.mark.asyncio
async def test_the_engine_limit_is_shared_across_projects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.search import resource_searches

    running = peak = 0

    async def pages(*args: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.01)
        running -= 1
        yield [{"name": "s"}]

    monkeypatch.setattr(resource_searches, "paginated_collection_query", pages)
    monkeypatch.setattr(
        resource_searches,
        "list_asset_names_in_project",
        _engines(*(f"{ENGINES}/us-east1/reasoningEngines/{n}" for n in range(12))),
    )

    async def read(project: str) -> int:
        return len(
            [
                batch
                async for batch in resource_searches.list_all_agent_sessions_per_project(
                    {"name": project}
                )
            ]
        )

    read_counts = await asyncio.gather(*(read(f"projects/{n}") for n in range(3)))

    assert read_counts == [12, 12, 12]
    from gcp_core.helpers.ratelimiter.base import MAXIMUM_CONCURRENT_REQUESTS

    assert peak == MAXIMUM_CONCURRENT_REQUESTS


@pytest.mark.asyncio
async def test_a_location_google_does_not_serve_is_named(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.errors import UnreachableLocationError
    from gcp_core.search import resource_searches

    async def pages(parent_url: str, *args: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        raise httpx.ConnectError("no name", request=httpx.Request("GET", parent_url))
        yield []

    monkeypatch.setattr(resource_searches, "paginated_collection_query", pages)

    with pytest.raises(
        UnreachableLocationError, match="rep.googleapis.com .*'us-east9'"
    ):
        async for _ in resource_searches.list_all_registry_agents_per_project(
            {"name": "projects/1"}, locations=["us-east9"]
        ):
            pass


@pytest.mark.asyncio
async def test_a_project_logs_once_however_many_engines_it_has(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.search import resource_searches

    async def no_pages(*args: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        return
        yield []

    logger = MagicMock()
    monkeypatch.setattr(resource_searches, "logger", logger)
    await _sessions(
        monkeypatch,
        _engines(*(f"{ENGINES}/us-east1/reasoningEngines/{n}" for n in range(5))),
        no_pages,
    )

    logger.info.assert_called_once()
    assert "5 agent engines" in logger.info.call_args.args[0]


RUNTIME_ASSET = (
    "//aiplatform.googleapis.com/projects/1/locations/us-east1/reasoningEngines/7"
)


def _revision(number: str, state: str = "ACTIVE") -> dict[str, Any]:
    return {
        "name": f"projects/1/locations/us-east1/reasoningEngines/7/runtimeRevisions/{number}",
        "state": state,
        "spec": {"large": "deployment spec"},
    }


@pytest.mark.asyncio
async def test_a_runtime_keeps_only_its_highest_numbered_revision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.search import resource_searches

    asked: list[tuple[str, str | None]] = []

    async def pages(
        parent_url: str, collection: str, *args: Any, **kwargs: Any
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        asked.append((f"{parent_url}/{collection}", kwargs.get("items_key")))
        yield [_revision("9"), _revision("10", "ARCHIVED")]

    monkeypatch.setattr(resource_searches, "paginated_collection_query", pages)
    runtime: dict[str, Any] = {"name": RUNTIME_ASSET}
    await resource_searches.enrich_with_revisions([runtime], include_revisions=True)

    assert asked == [
        (
            "https://us-east1-aiplatform.googleapis.com/v1beta1/projects/1/locations/us-east1/reasoningEngines/7/runtimeRevisions",
            "reasoningEngineRuntimeRevisions",
        )
    ]
    assert runtime["__revision"] == {"id": "10", "state": "ARCHIVED"}


@pytest.mark.asyncio
async def test_a_revision_without_a_state_or_a_numeric_id_does_not_fail_the_runtimes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.search import resource_searches

    stateless = _revision("12")
    del stateless["state"]

    async def pages(*args: Any, **kwargs: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        yield [_revision("9"), stateless, _revision("draft")]

    monkeypatch.setattr(resource_searches, "paginated_collection_query", pages)
    runtime: dict[str, Any] = {"name": RUNTIME_ASSET}
    await resource_searches.enrich_with_revisions([runtime], include_revisions=True)

    assert runtime["__revision"] == {"id": "12", "state": None}


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [403, 404, 500])
async def test_a_refused_revision_read_leaves_the_runtime_to_sync_without_a_version(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    from gcp_core.search import resource_searches

    async def refused(*args: Any, **kwargs: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        request = httpx.Request("GET", "https://example.com")
        raise httpx.HTTPStatusError(
            "refused", request=request, response=httpx.Response(status, request=request)
        )
        yield []

    monkeypatch.setattr(resource_searches, "paginated_collection_query", refused)
    runtime: dict[str, Any] = {"name": RUNTIME_ASSET}
    await resource_searches.enrich_with_revisions([runtime], include_revisions=True)

    assert runtime == {"name": RUNTIME_ASSET}


@pytest.mark.asyncio
async def test_a_failed_token_refresh_leaves_the_runtime_to_sync_without_a_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from google.auth.exceptions import RefreshError

    from gcp_core.search import resource_searches

    async def no_token(*args: Any, **kwargs: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        raise RefreshError("invalid_grant")
        yield []

    monkeypatch.setattr(resource_searches, "paginated_collection_query", no_token)
    runtime: dict[str, Any] = {"name": RUNTIME_ASSET}
    await resource_searches.enrich_with_revisions([runtime], include_revisions=True)

    assert runtime == {"name": RUNTIME_ASSET}


@pytest.mark.asyncio
async def test_revisions_are_not_read_unless_asked_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.search import resource_searches

    query = MagicMock()
    monkeypatch.setattr(resource_searches, "paginated_collection_query", query)
    runtime: dict[str, Any] = {"name": RUNTIME_ASSET}
    await resource_searches.enrich_with_revisions([runtime], include_revisions=False)

    query.assert_not_called()
    assert runtime == {"name": RUNTIME_ASSET}
