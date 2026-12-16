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
    the resync successful. Propagating makes `_resync_reconciliation` skip the delete phase.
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


@pytest.fixture(autouse=True)
def stub_the_token_mint() -> Generator[None, None, None]:
    """The holder mints lazily, so the tests get a real one and this stubs what it
    calls - the caching and refresh logic stays under test."""
    with patch(
        "gcp_core.search.agent_registry_query._get_oauth_token",
        AsyncMock(return_value="t"),
    ):
        yield


def _token() -> Any:
    from gcp_core.search.agent_registry_query import AgentRegistryToken

    return AgentRegistryToken()


def _rejection(status: int, reason: str | None) -> Any:

    body: dict[str, Any] = {"error": {"code": status, "message": "nope"}}
    if reason:
        body["error"]["details"] = [{"reason": reason}]
    request = httpx.Request("GET", "https://agentregistry.googleapis.com/v1/x")
    response = httpx.Response(status_code=status, json=body, request=request)
    return httpx.HTTPStatusError("rejected", request=request, response=response)


@pytest.mark.asyncio
async def test_agent_registry_listing_stamps_the_project_on_every_item(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gcp_core.search import resource_searches

    async def fake_pages(*args: Any, **kwargs: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        yield [{"name": "a/1"}, {"name": "a/2"}]

    monkeypatch.setattr(resource_searches, "paginated_agent_registry_query", fake_pages)
    project = {"name": "projects/123"}

    results: list[Any] = []
    async for batch in resource_searches.list_agent_registry_collection_per_project(
        project, "mcpServers", _token(), "gcpMcpServer"
    ):
        results.extend(batch)

    assert [item["__project"] for item in results] == [project, project]


@pytest.mark.asyncio
async def test_agent_registry_listing_asks_by_the_project_name_it_was_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Agent Registry echoes back whichever project form it was asked with, and the
    entity identifier is that `name`. `search_projects` returns `projects/<number>`, so
    passing the payload through untouched is what makes every identifier number-form,
    and keeps it consistent with the `__project.name` that the `project` relation and
    `gcpProject`'s own identifier both read. The `mcpServers` relation normalises an
    agent's own spelling onto this form.
    """
    from gcp_core.search import resource_searches

    seen: list[str] = []

    async def fake_pages(
        url: str, *args: Any, **kwargs: Any
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        seen.append(url)
        yield []

    monkeypatch.setattr(resource_searches, "paginated_agent_registry_query", fake_pages)
    project = {"name": "projects/308151239094", "project_id": "a-project"}

    async for _ in resource_searches.list_agent_registry_collection_per_project(
        project, "mcpServers", _token(), "gcpMcpServer"
    ):
        pass

    assert seen == [
        "https://agentregistry.googleapis.com/v1/projects/308151239094"
        "/locations/global/mcpServers"
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status, reason",
    [(403, "SERVICE_DISABLED"), (403, "BILLING_DISABLED"), (404, None)],
)
async def test_agent_registry_listing_ends_quietly_when_there_is_nothing_to_list(
    monkeypatch: pytest.MonkeyPatch, status: int, reason: str | None
) -> None:
    """Neither API is enabled per project by default and a project need not be billed,
    so `SERVICE_DISABLED` and `BILLING_DISABLED` are both common paths through the
    fan-out and both mean the project genuinely holds nothing. Raising would fail the
    kind for the whole org on the first such project, so the generator ends and the
    siblings carry on. Neither is the service account's fault, so neither logs an
    error."""
    from gcp_core.search import resource_searches

    async def fake_pages(*args: Any, **kwargs: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        raise _rejection(status, reason)
        yield  # pragma: no cover - unreachable, keeps this an async generator

    monkeypatch.setattr(resource_searches, "paginated_agent_registry_query", fake_pages)

    batches = [
        batch
        async for batch in resource_searches.list_agent_registry_collection_per_project(
            {"name": "projects/123"}, "skills", _token(), "gcpAgentSkill"
        )
    ]

    assert batches == []


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["IAM_PERMISSION_DENIED", None])
async def test_agent_registry_listing_ends_quietly_on_a_permission_denial(
    monkeypatch: pytest.MonkeyPatch, reason: str | None
) -> None:
    """The same choice the Pub/Sub listings make: one ungranted project must not fail
    the kind, because a failed kind stops the delete phase for every kind in the config.
    The probe is what catches a missing grant, testing both permissions per container
    before a resync runs."""
    from gcp_core.search import resource_searches

    async def fake_pages(*args: Any, **kwargs: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        raise _rejection(403, reason)
        yield  # pragma: no cover - unreachable, keeps this an async generator

    monkeypatch.setattr(resource_searches, "paginated_agent_registry_query", fake_pages)

    batches = [
        batch
        async for batch in resource_searches.list_agent_registry_collection_per_project(
            {"name": "projects/123"}, "skills", _token(), "gcpAgentSkill"
        )
    ]

    assert batches == []


@pytest.mark.asyncio
async def test_agent_registry_listing_reraises_anything_else(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 5xx is not a project that opted out, so it must reach `iterate_per_project`
    and fail the kind rather than silently emptying it before the delete phase."""
    from gcp_core.search import resource_searches

    async def fake_pages(*args: Any, **kwargs: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        raise _rejection(503, None)
        yield  # pragma: no cover - unreachable, keeps this an async generator

    monkeypatch.setattr(resource_searches, "paginated_agent_registry_query", fake_pages)

    with pytest.raises(httpx.HTTPStatusError):
        async for _ in resource_searches.list_agent_registry_collection_per_project(
            {"name": "projects/123"}, "mcpServers", _token(), "gcpMcpServer"
        ):
            pass


def test_rejection_reason_survives_a_body_it_cannot_read() -> None:
    """The reason decides whether a 403 ends the generator or fails the kind, so a body
    that is not Google-shaped has to read as 'no reason' rather than raise out of the
    handler that is deciding."""

    from gcp_core.search import resource_searches

    assert resource_searches._rejection_detail(_rejection(403, None))[0] == ""
    assert (
        resource_searches._rejection_detail(_rejection(403, "SERVICE_DISABLED"))[0]
        == "SERVICE_DISABLED"
    )

    request = httpx.Request("GET", "https://agentregistry.googleapis.com/v1/x")
    for body in ({"error": "forbidden"}, {"error": {"details": ["forbidden"]}}, {}):
        rejection = httpx.HTTPStatusError(
            "rejected",
            request=request,
            response=httpx.Response(status_code=403, json=body, request=request),
        )
        assert resource_searches._rejection_detail(rejection) == ("", "")


@pytest.mark.asyncio
async def test_the_mcp_server_listing_sends_no_filter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`mcpServers.list` does filter - `displayName=` narrows to 1 of 17 - but it
    validates nothing: `name`, `mcpServerId` and `description` all return 200 with an
    empty list rather than a 400. A typo would silently empty the kind, and this is an
    inventory with a delete phase behind it, so no selector is offered and nothing is
    sent."""
    from gcp_core.search import resource_searches

    seen: list[Any] = []

    async def fake_pages(
        url: str, data_key: str, token: str, params: Any = None, **kwargs: Any
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        seen.append(params)
        yield []

    monkeypatch.setattr(resource_searches, "paginated_agent_registry_query", fake_pages)

    async for _ in resource_searches.list_agent_registry_collection_per_project(
        {"name": "projects/123"}, "mcpServers", _token(), "gcpMcpServer"
    ):
        pass

    assert seen == [None]


@pytest.mark.asyncio
async def test_vertex_agents_are_listed_against_the_agent_platform_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Vertex agents are not an Agent Registry collection. `v1` and any location other
    than `global` both return 400, so the host and version are fixed rather than
    configurable, and the registry's host would 404."""
    from gcp_core.search import resource_searches
    from gcp_core.search.agent_registry_query import AIPLATFORM_HOST

    seen: list[str] = []

    async def fake_pages(
        url: str, data_key: str, token: str, params: Any = None, **kwargs: Any
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        seen.append(url)
        yield []

    monkeypatch.setattr(resource_searches, "paginated_agent_registry_query", fake_pages)

    async for _ in resource_searches.list_agent_registry_collection_per_project(
        {"name": "projects/123"},
        "agents",
        _token(),
        "gcpAgent",
        host=AIPLATFORM_HOST,
    ):
        pass

    assert seen == [
        "https://aiplatform.googleapis.com/v1beta1/projects/123"
        "/locations/global/agents"
    ]


@pytest.mark.asyncio
async def test_registry_agents_are_listed_against_the_registry_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both APIs serve a collection called `agents`, and they hold different agents -
    a Vertex agent does not appear in the registry. The host is what separates them."""
    from gcp_core.search import resource_searches

    seen: list[str] = []

    async def fake_pages(
        url: str, data_key: str, token: str, params: Any = None, **kwargs: Any
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        seen.append(url)
        yield []

    monkeypatch.setattr(resource_searches, "paginated_agent_registry_query", fake_pages)

    async for _ in resource_searches.list_agent_registry_collection_per_project(
        {"name": "projects/123"}, "agents", _token(), "gcpRegistryAgent"
    ):
        pass

    assert seen == [
        "https://agentregistry.googleapis.com/v1/projects/123"
        "/locations/global/agents"
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("host_attr", ["AGENT_REGISTRY_HOST", "AIPLATFORM_HOST"])
@pytest.mark.parametrize(
    "reason, expect_error",
    [
        ("SERVICE_DISABLED", False),
        ("BILLING_DISABLED", False),
        ("IAM_PERMISSION_DENIED", True),
        (None, True),
    ],
)
async def test_every_403_reason_is_handled_on_both_hosts(
    monkeypatch: pytest.MonkeyPatch,
    host_attr: str,
    reason: str | None,
    expect_error: bool,
) -> None:
    """Two independent inputs: which API refused, and why. `gcpAgent` is the only kind
    on the Agent Platform, so a message or log level that is right for Agent Registry
    can be wrong for it, and only the grid catches that. An unbilled project and a
    project without the API on are the customer's choices and log at info; a permission
    denial is ours and logs at error, as every other lister here does.
    """
    from gcp_core.search import resource_searches
    from gcp_core.search import agent_registry_query

    host = getattr(agent_registry_query, host_attr)

    async def fake_pages(*args: Any, **kwargs: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        raise _rejection(403, reason)
        yield  # pragma: no cover - unreachable, keeps this an async generator

    monkeypatch.setattr(resource_searches, "paginated_agent_registry_query", fake_pages)

    with (
        patch("gcp_core.search.resource_searches.logger.warning") as unreadable,
        patch("gcp_core.search.resource_searches.logger.error") as error,
    ):
        batches = [
            batch
            async for batch in resource_searches.list_agent_registry_collection_per_project(
                {"name": "projects/123"}, "agents", _token(), "gcpAgent", host=host
            )
        ]

    assert batches == [], "a 403 must end the generator, not fail the kind"
    assert (
        bool(error.call_args_list) is expect_error
    ), f"{reason} logged at the wrong level"

    if not expect_error:
        api = host.split("//")[1].split("/")[0]
        assert any(
            api in call.args[0] for call in unreadable.call_args_list
        ), f"the message for {reason} names the wrong API"


@pytest.mark.asyncio
async def test_a_rejected_filter_names_the_filter_and_reaches_the_caller(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A rejected filter is a 400 with no `reason` in `details[]`, so without its own
    branch it falls to the bare raise and the operator gets an ExceptionGroup in every
    project with nothing naming the selector they mistyped. Google's own message names
    the field, so it is logged verbatim."""
    from gcp_core.search import resource_searches

    request = httpx.Request("GET", "https://agentregistry.googleapis.com/v1/x")
    body = {
        "error": {
            "code": 400,
            "status": "INVALID_ARGUMENT",
            "message": 'The request was invalid: invalid filter: field "nosuchfield" is not supported',
        }
    }

    async def fake_pages(*args: Any, **kwargs: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        raise httpx.HTTPStatusError(
            "rejected",
            request=request,
            response=httpx.Response(status_code=400, json=body, request=request),
        )
        yield  # pragma: no cover - unreachable

    monkeypatch.setattr(resource_searches, "paginated_agent_registry_query", fake_pages)

    with (
        patch("gcp_core.search.resource_searches.logger.error") as error,
        pytest.raises(httpx.HTTPStatusError),
    ):
        async for _ in resource_searches.list_agent_registry_collection_per_project(
            {"name": "projects/123"}, "skills", _token(), "gcpAgentSkill"
        ):
            pass

    assert "nosuchfield" in error.call_args.args[0]


@pytest.mark.asyncio
async def test_the_unreadable_message_carries_googles_own_remediation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Google's 403 body names the console page that enables the API. Replacing it with
    wording of ours loses the link the operator needs."""
    from gcp_core.search import resource_searches

    request = httpx.Request("GET", "https://agentregistry.googleapis.com/v1/x")
    body = {
        "error": {
            "code": 403,
            "message": (
                "Agent Registry API has not been used in project p before or it is "
                "disabled. Enable it by visiting "
                "https://console.developers.google.com/apis/api/agentregistry.googleapis.com/overview"
            ),
            "details": [{"reason": "SERVICE_DISABLED"}],
        }
    }

    async def fake_pages(*args: Any, **kwargs: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        raise httpx.HTTPStatusError(
            "rejected",
            request=request,
            response=httpx.Response(status_code=403, json=body, request=request),
        )
        yield  # pragma: no cover - unreachable

    monkeypatch.setattr(resource_searches, "paginated_agent_registry_query", fake_pages)

    with patch("gcp_core.search.resource_searches.logger.warning") as unreadable:
        async for _ in resource_searches.list_agent_registry_collection_per_project(
            {"name": "projects/123"}, "skills", _token(), "gcpAgentSkill"
        ):
            pass

    assert "console.developers.google.com" in unreadable.call_args.args[0]
