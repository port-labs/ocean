import asyncio
from contextlib import contextmanager, ExitStack
from typing import Any, cast
from collections.abc import AsyncGenerator, Awaitable, Callable, Generator, Iterator
from concurrent.futures import ThreadPoolExecutor

from loguru import logger
from port_ocean.exceptions.core import KindNotImplementedException, OceanAbortException
import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from port_ocean.ocean import Ocean
from port_ocean.context.ocean import PortOceanContext
from port_ocean.core.handlers.port_app_config.models import (
    EntityMapping,
    MappingsConfig,
    PortAppConfig,
    PortResourceConfig,
    ResourceConfig,
    Selector,
)
from port_ocean.core.integrations.mixins import SyncRawMixin
from port_ocean.core.integrations.mixins.sync_raw import (
    _kind_failure_error_message,
    _log_kind_fetch_failure,
)
from port_ocean.core.handlers.entities_state_applier.port.applier import (
    HttpEntitiesStateApplier,
)
from port_ocean.core.handlers.entity_processor.jq_entity_processor import (
    JQEntityProcessor,
)
from port_ocean.core.models import LakehouseEventType, LakehouseOperation
from port_ocean.core.ocean_types import ETLPhase, RAW_RESULT
from port_ocean.context.event import event_context, EventType
from port_ocean.clients.port.types import UserAgentType
from port_ocean.clients.dsp.lifecycle import GranularityType
from port_ocean.helpers.metric.metric import SyncState
from datetime import datetime, UTC


class _TestProcessPoolExecutor(ThreadPoolExecutor):
    def __init__(self, *args: Any, mp_context: Any = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)


@pytest.fixture(autouse=True)
def mock_resource_monitoring() -> Generator[None, None, None]:
    with (
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.start_monitoring",
            AsyncMock(return_value=None),
        ),
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.stop_monitoring",
            AsyncMock(return_value=None),
        ),
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.start_kind_tracking",
            MagicMock(return_value=None),
        ),
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.stop_kind_tracking",
            MagicMock(return_value=None),
        ),
        patch(
            "port_ocean.core.handlers.entity_processor.jq_entity_processor.ProcessPoolExecutor",
            _TestProcessPoolExecutor,
        ),
    ):
        yield


@pytest.fixture(autouse=True)
def lifecycle_client(mock_ocean: Ocean) -> MagicMock:
    client = MagicMock()
    for name in (
        "notify_resync_started",
        "notify_resync_finished",
        "notify_resync_failed",
        "notify_resync_aborted",
        "notify_started",
        "notify_finished",
        "notify_failed",
        "notify_aborted",
    ):
        setattr(client, name, AsyncMock())
    client.get_resync_status = AsyncMock(return_value="running")
    mock_ocean.lifecycle_client = client
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore[method-assign]
    return client


@pytest.fixture
def mock_sync_raw_mixin(
    mock_entity_processor: JQEntityProcessor,
    mock_entities_state_applier: HttpEntitiesStateApplier,
    mock_port_app_config_handler: MagicMock,
) -> SyncRawMixin:
    sync_raw_mixin = SyncRawMixin()
    sync_raw_mixin._entity_processor = mock_entity_processor
    sync_raw_mixin._entities_state_applier = mock_entities_state_applier
    sync_raw_mixin._port_app_config_handler = mock_port_app_config_handler

    # Create raw data that matches the entity structure
    raw_data = [
        {
            "id": "entity_1",
            "name": "Entity 1",
            "service": "entity_3",
            "web_url": "https://example.com/entity1",
        },
        {
            "id": "entity_2",
            "name": "Entity 2",
            "service": "entity_4",
            "web_url": "https://example.com/entity2",
        },
        {
            "id": "entity_3",
            "name": "Entity 3",
            "service": "",
            "web_url": "https://example.com/entity3",
        },
        {
            "id": "entity_4",
            "name": "Entity 4",
            "service": "entity_3",
            "web_url": "https://example.com/entity4",
        },
        {
            "id": "entity_5",
            "name": "Entity 5",
            "service": "entity_1",
            "web_url": "https://example.com/entity5",
        },
    ]

    # Create an async generator that yields the raw data
    async def raw_results_generator() -> AsyncGenerator[list[dict[str, Any]], None]:
        yield raw_data

    # Return a list containing the async generator and an empty error list
    sync_raw_mixin._get_resource_raw_results = AsyncMock(return_value=([raw_results_generator()], []))  # type: ignore
    sync_raw_mixin._entity_processor.parse_items = AsyncMock(return_value=MagicMock())  # type: ignore

    return sync_raw_mixin


@pytest.fixture
def mock_sync_raw_mixin_with_jq_processor(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_context: PortOceanContext,
) -> SyncRawMixin:
    mock_sync_raw_mixin._entity_processor = JQEntityProcessor(mock_context)
    return mock_sync_raw_mixin


@contextmanager
def _raw_kind_lakehouse_patches(
    *,
    mock_sync_raw_mixin_with_jq_processor: SyncRawMixin,
    mock_ocean: Ocean,
    mock_resource_config: ResourceConfig,
    mock_batch: AsyncMock,
) -> Iterator[None]:
    with ExitStack() as stack:
        stack.enter_context(
            patch.object(
                mock_sync_raw_mixin_with_jq_processor.port_app_config_handler,
                "get_port_app_config",
                return_value=PortAppConfig(
                    enable_merge_entity=True,
                    delete_dependent_entities=True,
                    create_missing_related_entities=False,
                    resources=[mock_resource_config],
                ),
            )
        )
        stack.enter_context(
            patch(
                "port_ocean.core.integrations.mixins.sync_raw.ocean",
                mock_ocean,
            )
        )
        stack.enter_context(
            patch(
                "port_ocean.core.integrations.mixins.utils.ocean",
                mock_ocean,
            )
        )
        stack.enter_context(
            patch.object(
                mock_ocean.port_client, "post_integration_raw_data_batch", mock_batch
            )
        )
        yield


@pytest.mark.asyncio
async def test_register_raw_posts_upsert_to_lakehouse_without_applying_entities(
    mock_sync_raw_mixin_with_jq_processor: SyncRawMixin,
    mock_ocean: Ocean,
    mock_resource_config: ResourceConfig,
) -> None:
    kind = "service"
    raw_entity = [
        {"id": "entity_1", "name": "entity_1", "web_url": "https://example.com"},
    ]
    mock_batch = AsyncMock()
    upsert_mock = AsyncMock()

    async with event_context(EventType.HTTP_REQUEST, trigger_type="machine") as event:
        with (
            _raw_kind_lakehouse_patches(
                mock_sync_raw_mixin_with_jq_processor=mock_sync_raw_mixin_with_jq_processor,
                mock_ocean=mock_ocean,
                mock_resource_config=mock_resource_config,
                mock_batch=mock_batch,
            ),
            patch.object(
                mock_sync_raw_mixin_with_jq_processor.entities_state_applier,
                "upsert",
                upsert_mock,
            ),
        ):
            event.port_app_config = await mock_sync_raw_mixin_with_jq_processor.port_app_config_handler.get_port_app_config(
                use_cache=False
            )
            ambient_event_id = event.id
            registered = await mock_sync_raw_mixin_with_jq_processor.register_raw(
                kind, raw_entity, UserAgentType.exporter
            )

    assert registered == []
    upsert_mock.assert_not_called()
    mock_batch.assert_called_once()
    sync_id, batch = mock_batch.call_args[0]
    # Raw posts use a dedicated sync_id, not the ambient event/resync id.
    assert isinstance(sync_id, str) and sync_id
    assert sync_id != ambient_event_id
    assert batch["kind"] == kind
    assert batch["event_type"] == LakehouseEventType.LIVE_EVENT
    assert batch["data"][0]["metadata"]["operation"] == LakehouseOperation.UPSERT
    assert batch["data"][0]["items"] == raw_entity


@pytest.mark.asyncio
async def test_register_raw_raises_when_lakehouse_post_fails(
    mock_sync_raw_mixin_with_jq_processor: SyncRawMixin,
    mock_ocean: Ocean,
    mock_resource_config: ResourceConfig,
) -> None:
    kind = "service"
    raw_entity = [
        {"id": "entity_1", "name": "entity_1", "web_url": "https://example.com"},
    ]
    upsert_mock = AsyncMock()
    mock_batch = AsyncMock(side_effect=RuntimeError("lakehouse down"))

    async with event_context(EventType.HTTP_REQUEST, trigger_type="machine") as event:
        with (
            _raw_kind_lakehouse_patches(
                mock_sync_raw_mixin_with_jq_processor=mock_sync_raw_mixin_with_jq_processor,
                mock_ocean=mock_ocean,
                mock_resource_config=mock_resource_config,
                mock_batch=mock_batch,
            ),
            patch.object(
                mock_sync_raw_mixin_with_jq_processor.entities_state_applier,
                "upsert",
                upsert_mock,
            ),
            pytest.raises(RuntimeError, match="lakehouse down"),
        ):
            event.port_app_config = await mock_sync_raw_mixin_with_jq_processor.port_app_config_handler.get_port_app_config(
                use_cache=False
            )
            await mock_sync_raw_mixin_with_jq_processor.register_raw(
                kind, raw_entity, UserAgentType.exporter
            )

    upsert_mock.assert_not_called()


@pytest.mark.asyncio
async def test_register_raw_lakehouse_posts_without_event_context(
    mock_sync_raw_mixin_with_jq_processor: SyncRawMixin,
    mock_ocean: Ocean,
    mock_resource_config: ResourceConfig,
) -> None:
    """Raw lakehouse posts must work with no ambient event context."""
    kind = "service"
    raw_entity = [
        {"id": "entity_1", "name": "entity_1", "web_url": "https://example.com"},
    ]
    mock_batch = AsyncMock()

    with (
        _raw_kind_lakehouse_patches(
            mock_sync_raw_mixin_with_jq_processor=mock_sync_raw_mixin_with_jq_processor,
            mock_ocean=mock_ocean,
            mock_resource_config=mock_resource_config,
            mock_batch=mock_batch,
        ),
        patch.object(
            mock_sync_raw_mixin_with_jq_processor.entities_state_applier,
            "upsert",
            AsyncMock(),
        ),
    ):
        # Seed port app config without opening an event_context.
        mock_sync_raw_mixin_with_jq_processor.port_app_config_handler.get_port_app_config = (  # type: ignore[method-assign]
            AsyncMock(
                return_value=PortAppConfig(
                    enable_merge_entity=True,
                    delete_dependent_entities=True,
                    create_missing_related_entities=False,
                    resources=[mock_resource_config],
                )
            )
        )
        registered = await mock_sync_raw_mixin_with_jq_processor.register_raw(
            kind, raw_entity, UserAgentType.exporter
        )

    assert registered == []
    mock_batch.assert_called_once()
    sync_id, batch = mock_batch.call_args[0]
    assert isinstance(sync_id, str) and sync_id
    assert batch["event_type"] == LakehouseEventType.LIVE_EVENT
    assert batch["data"][0]["items"] == raw_entity


@pytest.mark.asyncio
async def test_unregister_raw_posts_delete_to_lakehouse_without_applying_entities(
    mock_sync_raw_mixin_with_jq_processor: SyncRawMixin,
    mock_ocean: Ocean,
    mock_context: PortOceanContext,
    monkeypatch: pytest.MonkeyPatch,
    mock_resource_config: ResourceConfig,
) -> None:
    kind = "service"
    raw_entity = [
        {"id": "entity_1", "name": "entity_1", "web_url": "https://example.com"},
    ]
    mock_batch = AsyncMock()
    delete_mock = AsyncMock()
    monkeypatch.setattr(mock_context.app, "is_saas", lambda: False)

    async with event_context(EventType.HTTP_REQUEST, trigger_type="machine") as event:
        with (
            _raw_kind_lakehouse_patches(
                mock_sync_raw_mixin_with_jq_processor=mock_sync_raw_mixin_with_jq_processor,
                mock_ocean=mock_ocean,
                mock_resource_config=mock_resource_config,
                mock_batch=mock_batch,
            ),
            patch.object(
                mock_sync_raw_mixin_with_jq_processor.entities_state_applier,
                "delete",
                delete_mock,
            ),
        ):
            event.port_app_config = await mock_sync_raw_mixin_with_jq_processor.port_app_config_handler.get_port_app_config(
                use_cache=False
            )
            unregistered = await mock_sync_raw_mixin_with_jq_processor.unregister_raw(
                kind, raw_entity, UserAgentType.exporter
            )

    assert unregistered == []
    delete_mock.assert_not_called()
    mock_batch.assert_called_once()
    _, batch = mock_batch.call_args[0]
    assert batch["event_type"] == LakehouseEventType.LIVE_EVENT
    assert batch["data"][0]["metadata"]["operation"] == LakehouseOperation.DELETE
    assert batch["data"][0]["items"] == raw_entity


@pytest.mark.asyncio
async def test_unregister_raw_raises_when_lakehouse_post_fails(
    mock_sync_raw_mixin_with_jq_processor: SyncRawMixin,
    mock_ocean: Ocean,
    mock_context: PortOceanContext,
    monkeypatch: pytest.MonkeyPatch,
    mock_resource_config: ResourceConfig,
) -> None:
    kind = "service"
    raw_entity = [
        {"id": "entity_1", "name": "entity_1", "web_url": "https://example.com"},
    ]
    delete_mock = AsyncMock()
    mock_batch = AsyncMock(side_effect=RuntimeError("lakehouse down"))
    monkeypatch.setattr(mock_context.app, "is_saas", lambda: False)

    async with event_context(EventType.HTTP_REQUEST, trigger_type="machine") as event:
        with (
            _raw_kind_lakehouse_patches(
                mock_sync_raw_mixin_with_jq_processor=mock_sync_raw_mixin_with_jq_processor,
                mock_ocean=mock_ocean,
                mock_resource_config=mock_resource_config,
                mock_batch=mock_batch,
            ),
            patch.object(
                mock_sync_raw_mixin_with_jq_processor.entities_state_applier,
                "delete",
                delete_mock,
            ),
            pytest.raises(RuntimeError, match="lakehouse down"),
        ):
            event.port_app_config = await mock_sync_raw_mixin_with_jq_processor.port_app_config_handler.get_port_app_config(
                use_cache=False
            )
            await mock_sync_raw_mixin_with_jq_processor.unregister_raw(
                kind, raw_entity, UserAgentType.exporter
            )

    delete_mock.assert_not_called()


@pytest.mark.asyncio
async def test_on_resync_start_hooks_are_called(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config: PortAppConfig,
    mock_ocean: Ocean,
) -> None:
    # Setup
    resync_start_called = False

    async def on_resync_start() -> None:
        nonlocal resync_start_called
        resync_start_called = True

    mock_sync_raw_mixin.on_resync_start(on_resync_start)
    mock_sync_raw_mixin._get_resource_raw_results = AsyncMock(return_value=([], []))  # type: ignore

    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore
    # Execute
    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(UTC)},
    ) as event:
        event.port_app_config = mock_port_app_config
        await mock_sync_raw_mixin.sync_raw_all(
            trigger_type="machine",
            user_agent_type=UserAgentType.exporter,
        )

    # Verify
    assert resync_start_called, "on_resync_start hook was not called"


@pytest.mark.asyncio
async def test_sync_raw_all_clears_blueprint_cache_on_start_and_finish(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config: PortAppConfig,
    mock_ocean: Ocean,
) -> None:
    invalidate_mock = MagicMock(wraps=mock_ocean.port_client.clear_blueprint_cache)
    mock_ocean.port_client.clear_blueprint_cache = invalidate_mock  # type: ignore[method-assign]
    mock_sync_raw_mixin._get_resource_raw_results = AsyncMock(return_value=([], []))  # type: ignore
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore

    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(UTC)},
    ) as event:
        event.port_app_config = mock_port_app_config
        await mock_sync_raw_mixin.sync_raw_all(
            trigger_type="machine",
            user_agent_type=UserAgentType.exporter,
        )

    assert invalidate_mock.call_count == 2


@pytest.mark.asyncio
async def test_sync_raw_all_returns_true_and_skips_sync_when_resources_empty(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config_handler: MagicMock,
    mock_ocean: Ocean,
) -> None:
    empty_config = PortAppConfig(resources=[])
    mock_port_app_config_handler.get_port_app_config = AsyncMock(
        return_value=empty_config
    )
    mock_sync_raw_mixin._get_resource_raw_results = AsyncMock(return_value=([], []))  # type: ignore[method-assign]
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore

    result = await mock_sync_raw_mixin.sync_raw_all(
        trigger_type="machine",
        user_agent_type=UserAgentType.exporter,
    )

    assert result is True
    mock_sync_raw_mixin._get_resource_raw_results.assert_not_called()


@pytest.mark.asyncio
async def test_sync_raw_all_empty_resources_notifies_dsp_lifecycle_when_enabled(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config_handler: MagicMock,
    mock_ocean: Ocean,
) -> None:
    empty_config = PortAppConfig(resources=[])
    mock_port_app_config_handler.get_port_app_config = AsyncMock(
        return_value=empty_config
    )
    mock_sync_raw_mixin._get_resource_raw_results = AsyncMock(return_value=([], []))  # type: ignore[method-assign]
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.config.integration.identifier = "integration-id"
    mock_ocean.config.integration.type = "integration-type"

    lifecycle_client = MagicMock()
    lifecycle_client.notify_resync_started = AsyncMock()
    lifecycle_client.notify_resync_finished = AsyncMock()
    lifecycle_client.notify_resync_failed = AsyncMock()
    lifecycle_client.notify_resync_aborted = AsyncMock()
    mock_ocean.lifecycle_client = lifecycle_client

    result = await mock_sync_raw_mixin.sync_raw_all(
        trigger_type="machine",
        user_agent_type=UserAgentType.exporter,
    )

    assert result is True
    mock_sync_raw_mixin._get_resource_raw_results.assert_not_called()
    lifecycle_client.notify_resync_started.assert_awaited_once()
    started_kwargs = lifecycle_client.notify_resync_started.await_args.kwargs
    assert started_kwargs["integration_id"] == "integration-id"
    assert started_kwargs["integration_type"] == "integration-type"
    assert started_kwargs["sync_type"] == "full_sync"
    assert started_kwargs["mapping"]["resources"] == []
    lifecycle_client.notify_resync_finished.assert_awaited_once()
    lifecycle_client.notify_resync_failed.assert_not_awaited()
    lifecycle_client.notify_resync_aborted.assert_not_awaited()


@pytest.mark.asyncio
async def test_multiple_on_resync_start_hooks_called_in_order(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config: PortAppConfig,
    mock_ocean: Ocean,
) -> None:
    # Setup
    call_order: list[str] = []

    async def on_resync_start1() -> None:
        call_order.append("on_resync_start1")

    async def on_resync_start2() -> None:
        call_order.append("on_resync_start2")

    mock_sync_raw_mixin.on_resync_start(on_resync_start1)
    mock_sync_raw_mixin.on_resync_start(on_resync_start2)
    mock_ocean.port_client.search_entities.return_value = []  # type: ignore
    mock_sync_raw_mixin._get_resource_raw_results = AsyncMock(return_value=([], []))  # type: ignore

    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore
    # Execute
    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(UTC)},
    ) as event:
        event.port_app_config = mock_port_app_config
        await mock_sync_raw_mixin.sync_raw_all(
            trigger_type="machine",
            user_agent_type=UserAgentType.exporter,
        )

    # Verify
    assert call_order == [
        "on_resync_start1",
        "on_resync_start2",
    ], "Hooks were not called in the correct order"


@pytest.mark.asyncio
async def test_kind_examples_are_sent_during_extraction(
    mock_sync_raw_mixin_with_jq_processor: SyncRawMixin,
    mock_ocean: Ocean,
) -> None:
    """Kind examples are sent by the extraction wrapper, even when the mapping
    could not produce entities from the raw data (identifier field is missing)."""
    # Create a resource config with a broken mapping (identifier field doesn't exist)
    broken_resource_config = ResourceConfig(
        kind="users",
        selector=Selector(query="true"),
        port=PortResourceConfig(
            entity=MappingsConfig(
                mappings=EntityMapping(
                    identifier=".nonexistent_field",  # This field doesn't exist in raw data
                    title=".name",
                    blueprint='"user"',
                    properties={"email": ".email"},
                    relations={},
                )
            )
        ),
    )

    broken_app_config = PortAppConfig(
        enable_merge_entity=True,
        delete_dependent_entities=True,
        create_missing_related_entities=False,
        resources=[broken_resource_config],
    )

    # Raw data - users with name and email, but NO .nonexistent_field
    raw_results = [
        {"name": "John Doe", "email": "john@example.com"},
        {"name": "Jane Smith", "email": "jane@example.com"},
        {"name": "Bob Wilson", "email": "bob@example.com"},
    ]

    # Mock the port client's ingest_integration_kind_examples method
    mock_ocean.port_client.ingest_integration_kind_examples = AsyncMock()  # type: ignore

    # Enable sending raw data examples
    mock_ocean.config.send_raw_data_examples = True

    async def resync_handler(kind: str) -> list[dict[str, Any]]:
        return raw_results

    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(UTC)},
    ) as event:
        event.port_app_config = broken_app_config

        extracted_results, errors = (
            await mock_sync_raw_mixin_with_jq_processor._execute_resync_tasks(
                [resync_handler],
                broken_resource_config,
                send_raw_data_examples_amount=2,
            )
        )
        assert errors == []

        # KEY ASSERTION: Examples should be sent even though transformation failed
        mock_ocean.port_client.ingest_integration_kind_examples.assert_called_once()

        # Verify the examples contain the raw data
        call_args = mock_ocean.port_client.ingest_integration_kind_examples.call_args
        kind_arg = call_args[0][0]
        examples_arg = call_args[0][1]

        assert kind_arg == "users", "Kind should be 'users'"
        assert len(examples_arg) == 2, "Should send 2 examples as requested"
        assert examples_arg[0] == {"name": "John Doe", "email": "john@example.com"}
        assert examples_arg[1] == {"name": "Jane Smith", "email": "jane@example.com"}


@pytest.mark.asyncio
async def test_on_resync_start_hook_error_prevents_resync(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config: PortAppConfig,
    mock_ocean: Ocean,
    lifecycle_client: MagicMock,
) -> None:
    resync_complete_called = False
    resync_proceeded = False
    lifecycle_poll_tasks: list[asyncio.Task[None]] = []
    real_create_task = asyncio.create_task

    async def on_resync_start() -> None:
        raise Exception("Before resync error")

    async def on_resync_complete() -> None:
        nonlocal resync_complete_called
        resync_complete_called = True

    async def idle_poll(_resync_id: str) -> None:
        await asyncio.sleep(3600)

    def capture_poll_task(coro: Any, *args: Any, **kwargs: Any) -> asyncio.Task[None]:
        task = real_create_task(coro, *args, **kwargs)
        lifecycle_poll_tasks.append(task)
        return task

    mock_sync_raw_mixin.on_resync_start(on_resync_start)
    mock_sync_raw_mixin.on_resync_complete(on_resync_complete)
    original_get_resource_raw_results = mock_sync_raw_mixin._get_resource_raw_results

    async def track_resync(*args: Any, **kwargs: Any) -> Any:
        nonlocal resync_proceeded
        resync_proceeded = True
        return await original_get_resource_raw_results(*args, **kwargs)

    mock_sync_raw_mixin._get_resource_raw_results = track_resync  # type: ignore

    with (
        patch.object(mock_sync_raw_mixin, "_poll_for_lifecycle_abort", idle_poll),
        patch("asyncio.create_task", side_effect=capture_poll_task),
    ):
        async with event_context(
            EventType.RESYNC,
            trigger_type="machine",
            attributes={"resync_start_time": datetime.now(UTC)},
        ) as event:
            event.port_app_config = mock_port_app_config
            with pytest.raises(Exception, match="Before resync error"):
                await mock_sync_raw_mixin.sync_raw_all(
                    trigger_type="machine",
                    user_agent_type=UserAgentType.exporter,
                )

    assert not resync_proceeded
    assert not resync_complete_called
    lifecycle_client.notify_resync_started.assert_awaited_once()
    lifecycle_client.notify_resync_failed.assert_awaited_once()
    lifecycle_client.notify_resync_finished.assert_not_awaited()
    assert len(lifecycle_poll_tasks) == 1
    assert lifecycle_poll_tasks[0].cancelled()


# ---------------------------------------------------------------------------
# ETL phase context tests (PR: ocean logging standardization)
# ---------------------------------------------------------------------------


def _capture_loguru_extras() -> tuple[list[dict[str, Any]], int]:
    """Add a loguru sink that captures record extras. Returns (records_list, sink_id)."""
    records: list[dict[str, Any]] = []
    sink_id = logger.add(lambda msg: records.append(dict(msg.record["extra"])))
    return records, sink_id


@pytest.mark.asyncio
async def test_register_in_batches_sets_extract_etl_phase_in_logger_context(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_resource_config: ResourceConfig,
    mock_port_app_config: PortAppConfig,
    mock_ocean: Ocean,
) -> None:
    from port_ocean.context.resource import resource_context

    # _get_resource_raw_results returns a list of items that are either dicts or async generators
    mock_sync_raw_mixin._get_resource_raw_results = AsyncMock(  # type: ignore
        return_value=([{"id": "1", "name": "entity_1"}], [])
    )
    buffer = MagicMock()
    buffer.add = AsyncMock()
    buffer.flush = AsyncMock()
    mock_ocean.metrics.set_metric = MagicMock()  # type: ignore
    mock_ocean.metrics.inc_metric = MagicMock()  # type: ignore

    records, sink_id = _capture_loguru_extras()
    try:
        with patch(
            "port_ocean.core.integrations.mixins.sync_raw.LakehouseBuffer",
            MagicMock(return_value=buffer),
        ):
            async with event_context(EventType.RESYNC, trigger_type="machine") as event:
                event.port_app_config = mock_port_app_config
                async with resource_context(mock_resource_config, 0):
                    await mock_sync_raw_mixin._register_in_batches(
                        mock_resource_config, index=0
                    )
    finally:
        logger.remove(sink_id)

    extract_records = [r for r in records if r.get("etl_phase") == ETLPhase.EXTRACT]
    assert len(extract_records) >= 2, "Expected at least 2 logs with etl_phase=extract"


@pytest.mark.asyncio
async def test_resync_raw_flush_failure_fails_the_kind(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_resource_config: ResourceConfig,
    mock_port_app_config: PortAppConfig,
    mock_ocean: Ocean,
    lifecycle_client: MagicMock,
) -> None:
    """A failed raw flush is not swallowed: the kind is marked failed and reported."""
    mock_sync_raw_mixin._get_resource_raw_results = AsyncMock(  # type: ignore
        return_value=([{"id": "1", "name": "entity_1"}], [])
    )
    mock_ocean.metrics.event_id = "resync-1"
    mock_ocean.config.integration.identifier = "integration-id"
    mock_ocean.config.integration.type = "integration-type"
    mock_ocean.metrics.set_metric = MagicMock()  # type: ignore
    mock_ocean.metrics.inc_metric = MagicMock()  # type: ignore
    mock_ocean.config.lakehouse_buffer_interval_seconds = 10.0
    mock_ocean.config.lakehouse_buffer_max_count = 100

    failing_context = MagicMock()
    failing_context.port_client.post_integration_raw_data_batch = AsyncMock(
        side_effect=RuntimeError("lake write failed")
    )
    with patch(
        "port_ocean.core.integrations.mixins.lakehouse_buffer.ocean", failing_context
    ):
        async with event_context(
            EventType.RESYNC,
            trigger_type="machine",
            attributes={"resync_start_time": datetime.now(UTC)},
        ) as event:
            event.port_app_config = mock_port_app_config
            entities, errors = await mock_sync_raw_mixin._process_resource(
                mock_resource_config,
                index=0,
                user_agent_type=UserAgentType.exporter,
            )

    assert entities == []
    assert [str(error) for error in errors] == ["lake write failed"]
    assert mock_ocean.metrics.sync_state == SyncState.FAILED
    lifecycle_client.notify_failed.assert_awaited_once()
    lifecycle_client.notify_finished.assert_not_awaited()


def _resource_config_for_kind(kind: str) -> ResourceConfig:
    return ResourceConfig(
        kind=kind,
        selector=Selector(query="true"),
        port=PortResourceConfig(
            entity=MappingsConfig(
                mappings=EntityMapping(
                    identifier=".id",
                    title=".name",
                    blueprint='"service"',
                    properties={"url": ".web_url"},
                    relations={},
                )
            )
        ),
    )


async def _resync_handler(kind: str) -> list[dict[str, str]]:
    return [{"id": "1"}]


@pytest.mark.asyncio
async def test_get_resource_raw_results_returns_error_for_unregistered_kind(
    mock_resource_config: ResourceConfig,
) -> None:
    # Arrange
    mixin = SyncRawMixin()

    # Act
    async with event_context(EventType.RESYNC, trigger_type="machine"):
        with patch.object(
            mixin,
            "_execute_resync_tasks",
            new_callable=AsyncMock,
        ) as mock_execute:
            results, errors = await mixin._get_resource_raw_results(
                mock_resource_config
            )

    # Assert
    mock_execute.assert_not_awaited()
    assert results == []
    assert len(errors) == 1
    assert isinstance(errors[0], KindNotImplementedException)
    assert mock_resource_config.kind in str(errors[0])


@pytest.mark.asyncio
async def test_get_resource_raw_results_proceeds_when_specific_kind_registered(
    mock_resource_config: ResourceConfig,
) -> None:
    # Arrange
    mixin = SyncRawMixin()
    mixin.on_resync(_resync_handler, kind=mock_resource_config.kind)

    # Act
    async with event_context(EventType.RESYNC, trigger_type="machine"):
        with patch.object(
            mixin,
            "_execute_resync_tasks",
            new_callable=AsyncMock,
            return_value=([], []),
        ) as mock_execute:
            results, errors = await mixin._get_resource_raw_results(
                mock_resource_config
            )

    # Assert
    mock_execute.assert_awaited_once()
    assert results == []
    assert errors == []


@pytest.mark.asyncio
async def test_get_resource_raw_results_proceeds_when_catch_all_registered() -> None:
    # Arrange
    mixin = SyncRawMixin()
    mixin.on_resync(_resync_handler, kind=None)
    resource_config = _resource_config_for_kind("pull-request")

    # Act
    async with event_context(EventType.RESYNC, trigger_type="machine"):
        with patch.object(
            mixin,
            "_execute_resync_tasks",
            new_callable=AsyncMock,
            return_value=([], []),
        ) as mock_execute:
            results, errors = await mixin._get_resource_raw_results(resource_config)

    # Assert
    mock_execute.assert_awaited_once()
    assert results == []
    assert errors == []


@pytest.mark.asyncio
async def test_get_resource_raw_results_proceeds_when_both_catch_all_and_specific_registered(
    mock_resource_config: ResourceConfig,
) -> None:
    # Arrange
    mixin = SyncRawMixin()
    mixin.on_resync(_resync_handler, kind=mock_resource_config.kind)
    mixin.on_resync(_resync_handler, kind=None)

    # Act
    async with event_context(EventType.RESYNC, trigger_type="machine"):
        with patch.object(
            mixin,
            "_execute_resync_tasks",
            new_callable=AsyncMock,
            return_value=([], []),
        ) as mock_execute:
            results, errors = await mixin._get_resource_raw_results(
                mock_resource_config
            )

    # Assert
    mock_execute.assert_awaited_once()
    assert results == []
    assert errors == []


@pytest.mark.asyncio
async def test_collect_resync_functions_returns_functions_without_setting_logger_context(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_resource_config: ResourceConfig,
) -> None:
    """The old code called logger.contextualize() without `with` — a no-op.
    Verify the removal doesn't break function collection and leaks no context."""
    records, sink_id = _capture_loguru_extras()
    try:
        fns = mock_sync_raw_mixin._collect_resync_functions(
            mock_resource_config,
            cast(
                dict[str | None, list[Callable[[str], Awaitable[RAW_RESULT]]]],
                mock_sync_raw_mixin.event_strategy.resync,
            ),
        )
    finally:
        logger.remove(sink_id)

    # No logs should have been emitted, and no `kind` context should be set
    assert isinstance(fns, list)
    assert all(
        "kind" not in r for r in records
    ), "Expected no logger context to be set by _collect_resync_functions"


@pytest.mark.asyncio
async def test_parse_items_sets_both_kind_and_resource_kind_in_logger_context(
    mock_sync_raw_mixin_with_jq_processor: SyncRawMixin,
    mock_resource_config: ResourceConfig,
) -> None:
    """base.py parse_items now contextualizes with both kind and resource_kind."""
    processor = mock_sync_raw_mixin_with_jq_processor.entity_processor

    records, sink_id = _capture_loguru_extras()
    try:
        await processor.parse_items(
            mapping=mock_resource_config,
            raw_data=[{"id": "1", "name": "test", "web_url": "https://example.com"}],
        )
    finally:
        logger.remove(sink_id)

    assert any(
        r.get("kind") == mock_resource_config.kind for r in records
    ), "Expected 'kind' to be set in logger context"
    assert any(
        r.get("resource_kind") == mock_resource_config.kind for r in records
    ), "Expected 'resource_kind' to be set in logger context"


@pytest.mark.asyncio
async def test_execute_resync_tasks_passes_examples_amount_to_each_async_generator(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_resource_config: ResourceConfig,
) -> None:
    async def generator_one(kind: str) -> AsyncGenerator[list[dict[str, Any]], None]:
        if False:
            yield [{"kind": kind}]

    async def generator_two(kind: str) -> AsyncGenerator[list[dict[str, Any]], None]:
        if False:
            yield [{"kind": kind}]

    wrapped_generator_one = generator_one("test-kind")
    wrapped_generator_two = generator_two("test-kind")

    with patch(
        "port_ocean.core.integrations.mixins.sync_raw.resync_generator_wrapper",
        side_effect=[wrapped_generator_one, wrapped_generator_two],
    ) as mock_wrapper:
        resync_handlers = [
            cast(Callable[[str], Awaitable[list[dict[Any, Any]]]], generator_one),
            cast(Callable[[str], Awaitable[list[dict[Any, Any]]]], generator_two),
        ]
        await mock_sync_raw_mixin._execute_resync_tasks(
            resync_handlers,
            mock_resource_config,
            send_raw_data_examples_amount=5,
        )

    assert mock_wrapper.call_count == 2
    assert mock_wrapper.call_args_list[0].kwargs == {"send_raw_data_examples_amount": 5}
    assert mock_wrapper.call_args_list[1].kwargs == {"send_raw_data_examples_amount": 5}


@pytest.mark.asyncio
async def test_process_resource_unexpected_exception_marks_kind_failed(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config: PortAppConfig,
    mock_ocean: Ocean,
) -> None:
    sync_states_at_report: list[str] = []

    async def capture_kind_report(*args: object, **kwargs: object) -> None:
        sync_states_at_report.append(mock_ocean.metrics.sync_state)

    mock_sync_raw_mixin._register_in_batches = AsyncMock(
        side_effect=RuntimeError("crash")
    )
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(  # type: ignore
        side_effect=capture_kind_report
    )

    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(UTC)},
    ) as event:
        event.port_app_config = mock_port_app_config
        await mock_sync_raw_mixin.sync_raw_all(
            trigger_type="machine",
            user_agent_type=UserAgentType.exporter,
        )

    assert SyncState.FAILED in sync_states_at_report


@pytest.mark.asyncio
async def test_process_resource_unexpected_exception_returns_error_in_results(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_resource_config: ResourceConfig,
    mock_port_app_config: PortAppConfig,
    mock_ocean: Ocean,
) -> None:
    mock_sync_raw_mixin._register_in_batches = AsyncMock(
        side_effect=RuntimeError("crash")
    )
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore

    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(UTC)},
    ) as event:
        event.port_app_config = mock_port_app_config
        entities, errors = await mock_sync_raw_mixin._process_resource(
            mock_resource_config,
            index=0,
            user_agent_type=UserAgentType.exporter,
        )

    assert entities == []
    assert len(errors) == 1
    assert isinstance(errors[0], RuntimeError)
    assert str(errors[0]) == "crash"
    assert mock_ocean.metrics.sync_state == SyncState.FAILED


@pytest.mark.asyncio
async def test_process_resource_dsp_notifies_lifecycle_kind_boundaries(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_resource_config: ResourceConfig,
    mock_ocean: Ocean,
) -> None:
    mock_sync_raw_mixin._register_in_batches = AsyncMock(return_value=([], []))
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.event_id = "resync-1"
    mock_ocean.config.integration.identifier = "integration-id"
    mock_ocean.config.integration.type = "integration-type"

    lifecycle_client = MagicMock()
    lifecycle_client.notify_started = AsyncMock()
    lifecycle_client.notify_finished = AsyncMock()
    lifecycle_client.notify_failed = AsyncMock()
    lifecycle_client.notify_aborted = AsyncMock()
    mock_ocean.lifecycle_client = lifecycle_client

    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(UTC)},
    ):
        entities, errors = await mock_sync_raw_mixin._process_resource(
            mock_resource_config,
            index=0,
            user_agent_type=UserAgentType.exporter,
        )

    assert entities == []
    assert errors == []
    lifecycle_client.notify_started.assert_awaited_once_with(
        event_id="resync-1",
        integration_id="integration-id",
        integration_type="integration-type",
        granularity=GranularityType.KIND,
        kind_identifier="service-0",
    )
    lifecycle_client.notify_finished.assert_awaited_once_with(
        event_id="resync-1",
        integration_type="integration-type",
        granularity=GranularityType.KIND,
        kind_identifier="service-0",
    )
    lifecycle_client.notify_failed.assert_not_awaited()
    lifecycle_client.notify_aborted.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_resource_missing_resync_id_skips_kind_lifecycle_and_logs_error(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_resource_config: ResourceConfig,
    mock_ocean: Ocean,
) -> None:
    mock_sync_raw_mixin._register_in_batches = AsyncMock(return_value=([], []))
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.event_id = None
    mock_ocean.config.integration.identifier = "integration-id"
    mock_ocean.config.integration.type = "integration-type"

    lifecycle_client = MagicMock()
    lifecycle_client.notify_started = AsyncMock()
    lifecycle_client.notify_finished = AsyncMock()
    mock_ocean.lifecycle_client = lifecycle_client

    messages: list[str] = []
    sink_id = logger.add(lambda msg: messages.append(msg.record["message"]))
    try:
        async with event_context(
            EventType.RESYNC,
            trigger_type="machine",
            attributes={"resync_start_time": datetime.now(UTC)},
        ):
            await mock_sync_raw_mixin._process_resource(
                mock_resource_config,
                index=0,
                user_agent_type=UserAgentType.exporter,
            )
    finally:
        logger.remove(sink_id)

    lifecycle_client.notify_started.assert_not_awaited()
    lifecycle_client.notify_finished.assert_not_awaited()
    assert any("missing resync event id" in message for message in messages)


def test_kind_failure_error_message_unwraps_exception_group_cause() -> None:
    leaf = RuntimeError("e2e-kind-terminal-probe: intentional extract failure")
    abort = OceanAbortException(f"Failed to execute resync function, error: {leaf}")
    abort.__cause__ = leaf
    group = ExceptionGroup(
        "At least one of the resync generator iterations failed",
        [abort],
    )

    assert (
        _kind_failure_error_message([group])
        == "e2e-kind-terminal-probe: intentional extract failure"
    )


def test_kind_failure_error_message_plain_exception() -> None:
    assert _kind_failure_error_message([RuntimeError("crash")]) == "crash"
    assert _kind_failure_error_message([]) is None


def test_log_kind_fetch_failure_writes_error_extract_log() -> None:
    records: list[dict[str, Any]] = []

    def sink(message: Any) -> None:
        records.append(message.record)

    handler_id = logger.add(sink, level="ERROR")
    try:
        # Resync binds the sync id as event_id on the logger (event_context).
        with logger.contextualize(event_id="resync-1"):
            _log_kind_fetch_failure("service-0", [RuntimeError("boom")])
    finally:
        logger.remove(handler_id)

    assert any(
        r["message"] == "Fetch failed: boom"
        and r["extra"].get("etl_phase") == ETLPhase.EXTRACT
        and r["extra"].get("kind_identifier") == "service-0"
        and r["extra"].get("event_id") == "resync-1"
        and "failed_entity" not in r["extra"]
        for r in records
    ), f"expected ERROR extract log with event_id from logger context, got {records!r}"


@pytest.mark.asyncio
async def test_process_resource_dsp_notifies_kind_failed(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_resource_config: ResourceConfig,
    mock_ocean: Ocean,
) -> None:
    mock_sync_raw_mixin._register_in_batches = AsyncMock(
        side_effect=RuntimeError("crash")
    )
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.event_id = "resync-1"
    mock_ocean.config.integration.identifier = "integration-id"
    mock_ocean.config.integration.type = "integration-type"

    lifecycle_client = MagicMock()
    lifecycle_client.notify_started = AsyncMock()
    lifecycle_client.notify_finished = AsyncMock()
    lifecycle_client.notify_failed = AsyncMock()
    lifecycle_client.notify_aborted = AsyncMock()
    mock_ocean.lifecycle_client = lifecycle_client

    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(UTC)},
    ):
        entities, errors = await mock_sync_raw_mixin._process_resource(
            mock_resource_config,
            index=0,
            user_agent_type=UserAgentType.exporter,
        )

    assert entities == []
    assert len(errors) == 1
    assert str(errors[0]) == "crash"
    assert mock_ocean.metrics.sync_state == SyncState.FAILED
    lifecycle_client.notify_failed.assert_awaited_once_with(
        event_id="resync-1",
        granularity=GranularityType.KIND,
        kind_identifier="service-0",
    )
    lifecycle_client.notify_finished.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_resource_incremental_dsp_notifies_kind_finished(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_resource_config: ResourceConfig,
    mock_ocean: Ocean,
) -> None:
    mock_sync_raw_mixin._register_in_batches = AsyncMock(return_value=([], []))
    mock_ocean.metrics.event_id = "incremental-resync-1"
    mock_ocean.config.integration.identifier = "integration-id"
    mock_ocean.config.integration.type = "integration-type"

    lifecycle_client = MagicMock()
    lifecycle_client.notify_started = AsyncMock()
    lifecycle_client.notify_finished = AsyncMock()
    lifecycle_client.notify_failed = AsyncMock()
    lifecycle_client.notify_aborted = AsyncMock()
    mock_ocean.lifecycle_client = lifecycle_client

    async with event_context(
        EventType.INCREMENTAL_RESYNC,
        trigger_type="machine",
    ):
        entities, errors = await mock_sync_raw_mixin._process_resource(
            mock_resource_config,
            index=0,
            user_agent_type=UserAgentType.exporter,
        )

    assert entities == []
    assert errors == []
    lifecycle_client.notify_started.assert_awaited_once_with(
        event_id="incremental-resync-1",
        integration_id="integration-id",
        integration_type="integration-type",
        granularity=GranularityType.KIND,
        kind_identifier="service-0",
    )
    lifecycle_client.notify_finished.assert_awaited_once_with(
        event_id="incremental-resync-1",
        integration_type="integration-type",
        granularity=GranularityType.KIND,
        kind_identifier="service-0",
    )
    lifecycle_client.notify_failed.assert_not_awaited()
    lifecycle_client.notify_aborted.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_resource_incremental_dsp_notifies_kind_aborted(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_resource_config: ResourceConfig,
    mock_ocean: Ocean,
) -> None:
    mock_sync_raw_mixin._register_in_batches = AsyncMock(
        side_effect=asyncio.CancelledError
    )
    mock_ocean.metrics.event_id = "incremental-resync-1"
    mock_ocean.config.integration.identifier = "integration-id"
    mock_ocean.config.integration.type = "integration-type"

    lifecycle_client = MagicMock()
    lifecycle_client.notify_started = AsyncMock()
    lifecycle_client.notify_finished = AsyncMock()
    lifecycle_client.notify_failed = AsyncMock()
    lifecycle_client.notify_aborted = AsyncMock()
    mock_ocean.lifecycle_client = lifecycle_client

    with pytest.raises(asyncio.CancelledError):
        async with event_context(
            EventType.INCREMENTAL_RESYNC,
            trigger_type="machine",
        ):
            await mock_sync_raw_mixin._process_resource(
                mock_resource_config,
                index=0,
                user_agent_type=UserAgentType.exporter,
            )

    lifecycle_client.notify_started.assert_awaited_once()
    lifecycle_client.notify_aborted.assert_awaited_once_with(
        event_id="incremental-resync-1",
        granularity=GranularityType.KIND,
        kind_identifier="service-0",
    )
    lifecycle_client.notify_finished.assert_not_awaited()
    lifecycle_client.notify_failed.assert_not_awaited()


@pytest.mark.asyncio
async def test_sync_raw_all_dsp_notifies_resync_started_with_mapping(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config: PortAppConfig,
    mock_ocean: Ocean,
) -> None:
    mock_sync_raw_mixin.process_resource = AsyncMock(return_value=([], []))  # type: ignore[method-assign]
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.config.integration.identifier = "integration-id"
    mock_ocean.config.integration.type = "integration-type"

    lifecycle_client = MagicMock()
    lifecycle_client.notify_resync_started = AsyncMock()
    lifecycle_client.notify_resync_finished = AsyncMock()
    lifecycle_client.notify_resync_failed = AsyncMock()
    lifecycle_client.notify_resync_aborted = AsyncMock()
    mock_ocean.lifecycle_client = lifecycle_client

    expected_mapping = mock_port_app_config.to_dsp_lifecycle_mapping()

    await mock_sync_raw_mixin.sync_raw_all(
        trigger_type="machine",
        user_agent_type=UserAgentType.exporter,
    )

    lifecycle_client.notify_resync_started.assert_awaited_once()
    call_kwargs = lifecycle_client.notify_resync_started.await_args.kwargs
    assert call_kwargs["integration_id"] == "integration-id"
    assert call_kwargs["integration_type"] == "integration-type"
    assert call_kwargs["sync_type"] == "full_sync"
    assert call_kwargs["mapping"] == expected_mapping
    mappings = call_kwargs["mapping"]["resources"][0]["port"]["entity"]["mappings"]
    assert isinstance(mappings, list)
    assert len(mappings) == 1
    lifecycle_client.notify_resync_finished.assert_awaited_once()
    finished_kwargs = lifecycle_client.notify_resync_finished.await_args.kwargs
    assert "sync_type" not in finished_kwargs
    assert mock_ocean.metrics.event_id != ""


@pytest.mark.asyncio
async def test_poll_for_lifecycle_abort_aborts_event(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_ocean: Ocean,
) -> None:
    mock_ocean.lifecycle_client = MagicMock()
    mock_ocean.lifecycle_client.get_resync_status = AsyncMock(return_value="aborted")

    with patch(
        "port_ocean.core.integrations.mixins.sync_raw.asyncio.sleep", AsyncMock()
    ):
        async with event_context(
            EventType.RESYNC,
            trigger_type="machine",
            attributes={"resync_start_time": datetime.now(UTC)},
        ) as current_event:
            assert not current_event.aborted
            await mock_sync_raw_mixin._poll_for_lifecycle_abort("resync-1")
            assert current_event.aborted


@pytest.mark.asyncio
async def test_sync_raw_all_ignores_poll_task_failure_and_completes_cleanup(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config: PortAppConfig,
    mock_ocean: Ocean,
) -> None:
    mock_sync_raw_mixin._poll_for_lifecycle_abort = AsyncMock(  # type: ignore[method-assign]
        side_effect=RuntimeError("poll failed")
    )
    mock_sync_raw_mixin._get_resource_raw_results = AsyncMock(return_value=([], []))  # type: ignore
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.port_client.search_entities = AsyncMock(return_value=[])  # type: ignore
    mock_ocean.lifecycle_client = MagicMock()
    mock_ocean.lifecycle_client.notify_started = AsyncMock()
    mock_ocean.lifecycle_client.notify_finished = AsyncMock()
    mock_ocean.lifecycle_client.notify_failed = AsyncMock()
    mock_ocean.lifecycle_client.notify_resync_started = AsyncMock()
    mock_ocean.lifecycle_client.notify_resync_finished = AsyncMock()
    mock_ocean.lifecycle_client.notify_resync_failed = AsyncMock()

    clear_cache = AsyncMock()
    clear_blueprint_cache = MagicMock()
    mock_ocean.cache_provider.clear = clear_cache  # type: ignore[method-assign]
    mock_ocean.port_client.clear_blueprint_cache = clear_blueprint_cache  # type: ignore[method-assign]

    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(UTC)},
    ) as event:
        event.port_app_config = mock_port_app_config
        result = await mock_sync_raw_mixin.sync_raw_all(
            trigger_type="machine",
            user_agent_type=UserAgentType.exporter,
        )

    assert result is True
    assert clear_cache.await_count == 2
    assert clear_blueprint_cache.call_count == 2
