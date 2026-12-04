import asyncio
from contextlib import contextmanager, ExitStack
from graphlib import CycleError
from typing import Any, AsyncGenerator, Awaitable, Callable, Generator, Iterator, cast
from concurrent.futures import ThreadPoolExecutor

from loguru import logger
from port_ocean.core.utils.entity_topological_sorter import EntityTopologicalSorter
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
from port_ocean.core.models import Entity, LakehouseEventType, LakehouseOperation
from port_ocean.core.ocean_types import ETLPhase, RAW_RESULT
from port_ocean.context.event import event_context, EventType
from port_ocean.clients.port.types import UserAgentType
from port_ocean.clients.dsp.lifecycle import GranularityType
from port_ocean.helpers.metric.metric import MetricResourceKind, SyncState
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Optional
from port_ocean.tests.core.conftest import create_entity, no_op_event_context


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


@pytest.mark.asyncio
async def test_sync_raw_mixin_self_dependency(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_ocean: Ocean,
) -> None:
    mock_ocean.config.upsert_entities_batch_max_length = 20
    mock_ocean.config.upsert_entities_batch_max_size_in_bytes = 1024 * 1024

    entities_params = [
        ("entity_1", "service", {"service": "entity_1"}, True),
        ("entity_2", "service", {"service": "entity_2"}, False),
    ]
    entities = [create_entity(*entity_param) for entity_param in entities_params]

    calc_result_mock = MagicMock()
    calc_result_mock.entity_selector_diff = EntitySelectorDiff(
        passed=entities, failed=[]  # No failed entities in this test case
    )
    calc_result_mock.errors = []  # No errors in this test case
    calc_result_mock.number_of_transformed_entities = len(
        entities
    )  # Add this to match real behavior
    calc_result_mock.misconfigured_entity_keys = {}  # Add this to match real behavior

    mock_sync_raw_mixin.entity_processor.parse_items = AsyncMock(return_value=calc_result_mock)  # type: ignore

    mock_order_by_entities_dependencies = MagicMock(
        side_effect=EntityTopologicalSorter.order_by_entities_dependencies
    )
    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(timezone.utc)},
    ) as event:
        app_config = (
            await mock_sync_raw_mixin.port_app_config_handler.get_port_app_config(
                use_cache=False
            )
        )
        event.port_app_config = app_config
        event.entity_topological_sorter.register_entity = MagicMock(side_effect=event.entity_topological_sorter.register_entity)  # type: ignore
        event.entity_topological_sorter.get_entities = MagicMock(side_effect=event.entity_topological_sorter.get_entities)  # type: ignore

        with patch(
            "port_ocean.core.integrations.mixins.sync_raw.event_context",
            lambda *args, **kwargs: no_op_event_context(event),
        ):
            with patch(
                "port_ocean.core.utils.entity_topological_sorter.EntityTopologicalSorter.order_by_entities_dependencies",
                mock_order_by_entities_dependencies,
            ):

                res = await mock_sync_raw_mixin.sync_raw_all(
                    trigger_type="machine", user_agent_type=UserAgentType.exporter
                )
                assert res is True

                assert (
                    len(event.entity_topological_sorter.entities) == 1
                ), "Expected one failed entity callback due to retry logic"
                assert event.entity_topological_sorter.register_entity.call_count == 1
                assert event.entity_topological_sorter.get_entities.call_count == 1

                assert mock_order_by_entities_dependencies.call_count == 1
                assert [
                    call[0][0][0].identifier
                    for call in mock_order_by_entities_dependencies.call_args_list
                ] == [
                    entity.identifier
                    for entity in entities
                    if entity.identifier == "entity_1"
                ]

                # Add assertions for actual metrics
                metrics = mock_ocean.metrics.generate_metrics()
                assert len(metrics) == 3

                # Verify object counts
                for metric in metrics:
                    if metric["kind"] == "project":
                        assert (
                            metric["metrics"]["phase"]["extract"]["object_count_type"][
                                "raw_extracted"
                            ]["object_count"]
                            == 5
                        )
                        assert (
                            metric["metrics"]["phase"]["transform"][
                                "object_count_type"
                            ]["transformed"]["object_count"]
                            == 2
                        )
                        assert (
                            metric["metrics"]["phase"]["transform"][
                                "object_count_type"
                            ]["filtered_out"]["object_count"]
                            == 3
                        )
                        assert (
                            metric["metrics"]["phase"]["load"]["object_count_type"][
                                "failed"
                            ]["object_count"]
                            == 1
                        )
                        assert (
                            metric["metrics"]["phase"]["load"]["object_count_type"][
                                "loaded"
                            ]["object_count"]
                            == 1
                        )

                        # Verify success
                        assert metric["metrics"]["phase"]["resync"]["success"] == 1

                        # Verify sync state
                        assert metric["syncState"] == "completed"

                    if metric["kind"] == "reconciliation":
                        assert (
                            metric["metrics"]["phase"]["load"]["object_count_type"][
                                "failed"
                            ]["object_count"]
                            == 1
                        )


@pytest.mark.asyncio
async def test_sync_raw_mixin_circular_dependency(
    mock_sync_raw_mixin: SyncRawMixin, mock_ocean: Ocean
) -> None:
    mock_ocean.config.upsert_entities_batch_max_length = 20
    mock_ocean.config.upsert_entities_batch_max_size_in_bytes = 1024 * 1024

    entities_params = [
        ("entity_1", "service", {"service": "entity_2"}, True),
        ("entity_2", "service", {"service": "entity_1"}, True),
    ]
    entities = [create_entity(*entity_param) for entity_param in entities_params]

    calc_result_mock = MagicMock()
    calc_result_mock.entity_selector_diff = EntitySelectorDiff(
        passed=entities, failed=[]  # No failed entities in this test case
    )
    calc_result_mock.errors = []  # No errors in this test case
    calc_result_mock.number_of_transformed_entities = len(
        entities
    )  # Add this to match real behavior
    calc_result_mock.misconfigured_entity_keys = {}  # Add this to match real behavior

    mock_sync_raw_mixin.entity_processor.parse_items = AsyncMock(return_value=calc_result_mock)  # type: ignore

    mock_order_by_entities_dependencies = MagicMock(
        side_effect=EntityTopologicalSorter.order_by_entities_dependencies
    )
    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(timezone.utc)},
    ) as event:
        app_config = (
            await mock_sync_raw_mixin.port_app_config_handler.get_port_app_config(
                use_cache=False
            )
        )
        event.port_app_config = app_config
        org = event.entity_topological_sorter.register_entity

        def mock_register_entity(*args: Any, **kwargs: Any) -> Any:
            entity = args[0]
            entity.properties["mock_is_to_fail"] = False
            return org(*args, **kwargs)

        event.entity_topological_sorter.register_entity = MagicMock(side_effect=mock_register_entity)  # type: ignore
        raiesed_error_handle_failed = []
        org_get_entities = event.entity_topological_sorter.get_entities

        def handle_failed_wrapper(*args: Any, **kwargs: Any) -> Any:
            try:
                return list(org_get_entities(*args, **kwargs))
            except Exception as e:
                raiesed_error_handle_failed.append(e)
                raise e

        event.entity_topological_sorter.get_entities = MagicMock(side_effect=lambda *args, **kwargs: handle_failed_wrapper(*args, **kwargs))  # type: ignore

        with patch(
            "port_ocean.core.integrations.mixins.sync_raw.event_context",
            lambda *args, **kwargs: no_op_event_context(event),
        ):
            with patch(
                "port_ocean.core.utils.entity_topological_sorter.EntityTopologicalSorter.order_by_entities_dependencies",
                mock_order_by_entities_dependencies,
            ):

                res = await mock_sync_raw_mixin.sync_raw_all(
                    trigger_type="machine", user_agent_type=UserAgentType.exporter
                )
                assert res is True

                assert (
                    len(event.entity_topological_sorter.entities) == 2
                ), "Expected one failed entity callback due to retry logic"
                assert event.entity_topological_sorter.register_entity.call_count == 2
                assert event.entity_topological_sorter.get_entities.call_count == 2
                assert [
                    call[0]
                    for call in event.entity_topological_sorter.get_entities.call_args_list
                ] == [(), (False,)]
                assert len(raiesed_error_handle_failed) == 1
                assert isinstance(raiesed_error_handle_failed[0], OceanAbortException)
                assert isinstance(raiesed_error_handle_failed[0].__cause__, CycleError)
                assert (
                    len(mock_ocean.port_client.client.post.call_args_list)  # type: ignore
                    - len(entities)
                    == 1
                )

                # Add assertions for actual metrics
                metrics = mock_ocean.metrics.generate_metrics()
                assert len(metrics) == 3

                # Verify object counts
                for metric in metrics:
                    if metric["kind"] == "project":
                        assert (
                            metric["metrics"]["phase"]["extract"]["object_count_type"][
                                "raw_extracted"
                            ]["object_count"]
                            == 5
                        )
                        assert (
                            metric["metrics"]["phase"]["transform"][
                                "object_count_type"
                            ]["transformed"]["object_count"]
                            == 2
                        )
                        assert (
                            metric["metrics"]["phase"]["transform"][
                                "object_count_type"
                            ]["filtered_out"]["object_count"]
                            == 3
                        )
                        assert (
                            metric["metrics"]["phase"]["load"]["object_count_type"][
                                "failed"
                            ]["object_count"]
                            == 2
                        )
                        assert (
                            metric["metrics"]["phase"]["load"]["object_count_type"][
                                "loaded"
                            ]["object_count"]
                            == 0
                        )

                        # Verify success
                        assert metric["metrics"]["phase"]["resync"]["success"] == 1

                        # Verify sync state
                        assert metric["syncState"] == "completed"

                    if metric["kind"] == "reconciliation":
                        assert (
                            metric["metrics"]["phase"]["load"]["object_count_type"][
                                "loaded"
                            ]["object_count"]
                            == 2
                        )


@pytest.mark.asyncio
async def test_sync_raw_mixin_dependency(
    mock_sync_raw_mixin: SyncRawMixin, mock_ocean: Ocean
) -> None:
    mock_ocean.config.upsert_entities_batch_max_length = 20
    mock_ocean.config.upsert_entities_batch_max_size_in_bytes = 1024 * 1024

    entities_params = [
        ("entity_1", "service", {"service": "entity_3"}, True),
        ("entity_2", "service", {"service": "entity_4"}, True),
        ("entity_3", "service", {"service": ""}, True),
        ("entity_4", "service", {"service": "entity_3"}, True),
        ("entity_5", "service", {"service": "entity_1"}, True),
    ]
    entities = [create_entity(*entity_param) for entity_param in entities_params]

    # Create a more realistic CalculationResult mock
    calc_result_mock = MagicMock()
    calc_result_mock.entity_selector_diff = EntitySelectorDiff(
        passed=entities, failed=[]  # No failed entities in this test case
    )
    calc_result_mock.errors = []  # No errors in this test case
    calc_result_mock.number_of_transformed_entities = len(
        entities
    )  # Add this to match real behavior
    calc_result_mock.misconfigured_entity_keys = {}  # Add this to match real behavior

    # Mock the parse_items method to return our realistic mock
    mock_sync_raw_mixin.entity_processor.parse_items = AsyncMock(return_value=calc_result_mock)  # type: ignore

    mock_order_by_entities_dependencies = MagicMock(
        side_effect=EntityTopologicalSorter.order_by_entities_dependencies
    )
    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(timezone.utc)},
    ) as event:
        app_config = (
            await mock_sync_raw_mixin.port_app_config_handler.get_port_app_config(
                use_cache=False
            )
        )
        event.port_app_config = app_config
        org = event.entity_topological_sorter.register_entity

        def mock_register_entity(*args: Any, **kwargs: Any) -> None:
            entity = args[0]
            entity.properties["mock_is_to_fail"] = False
            return org(*args, **kwargs)

        event.entity_topological_sorter.register_entity = MagicMock(side_effect=mock_register_entity)  # type: ignore
        raiesed_error_handle_failed = []
        org_event_get_entities = event.entity_topological_sorter.get_entities

        def get_entities_wrapper(*args: Any, **kwargs: Any) -> Any:
            try:
                return org_event_get_entities(*args, **kwargs)
            except Exception as e:
                raiesed_error_handle_failed.append(e)
                raise e

        event.entity_topological_sorter.get_entities = MagicMock(side_effect=lambda *args, **kwargs: get_entities_wrapper(*args, **kwargs))  # type: ignore

        with patch(
            "port_ocean.core.integrations.mixins.sync_raw.event_context",
            lambda *args, **kwargs: no_op_event_context(event),
        ):
            with patch(
                "port_ocean.core.utils.entity_topological_sorter.EntityTopologicalSorter.order_by_entities_dependencies",
                mock_order_by_entities_dependencies,
            ):

                res = await mock_sync_raw_mixin.sync_raw_all(
                    trigger_type="machine", user_agent_type=UserAgentType.exporter
                )
                assert res is True

                assert event.entity_topological_sorter.register_entity.call_count == 5
                assert (
                    len(event.entity_topological_sorter.entities) == 5
                ), "Expected one failed entity callback due to retry logic"
                assert event.entity_topological_sorter.get_entities.call_count == 1
                assert len(raiesed_error_handle_failed) == 0
                assert mock_ocean.port_client.client.post.call_count == 6  # type: ignore
                assert mock_order_by_entities_dependencies.call_count == 1

                result_bulk = mock_ocean.port_client.client.post.call_args_list[0]  # type: ignore
                result_non_bulk = mock_ocean.port_client.client.post.call_args_list[1:6]  # type: ignore

                assert "-".join(
                    [
                        entity.get("identifier")
                        for entity in result_bulk[1].get("json").get("entities")
                    ]
                ) == "-".join([entity.identifier for entity in entities])
                assert "-".join(
                    [call[1].get("json").get("identifier") for call in result_non_bulk]
                ) in (
                    "entity_3-entity_4-entity_1-entity_2-entity_5",
                    "entity_3-entity_4-entity_1-entity_5-entity_2",
                    "entity_3-entity_1-entity_4-entity_2-entity_5",
                    "entity_3-entity_1-entity_4-entity_5-entity_2",
                )

                # Add assertions for actual metrics
                metrics = mock_ocean.metrics.generate_metrics()
                assert len(metrics) == 3

                # Verify object counts
                for metric in metrics:
                    if metric["kind"] == "project":
                        assert (
                            metric["metrics"]["phase"]["extract"]["object_count_type"][
                                "raw_extracted"
                            ]["object_count"]
                            == 5
                        )
                        assert (
                            metric["metrics"]["phase"]["transform"][
                                "object_count_type"
                            ]["transformed"]["object_count"]
                            == 5
                        )
                        assert (
                            metric["metrics"]["phase"]["transform"][
                                "object_count_type"
                            ]["filtered_out"]["object_count"]
                            == 0
                        )
                        assert (
                            metric["metrics"]["phase"]["load"]["object_count_type"][
                                "failed"
                            ]["object_count"]
                            == 5
                        )

                        # Verify success
                        assert metric["metrics"]["phase"]["resync"]["success"] == 1

                        # Verify sync state
                        assert metric["syncState"] == "completed"

                    if metric["kind"] == "reconciliation":
                        assert (
                            metric["metrics"]["phase"]["load"]["object_count_type"][
                                "loaded"
                            ]["object_count"]
                            == 5
                        )


@pytest.mark.asyncio
async def test_register_raw(
    mock_sync_raw_mixin_with_jq_processor: SyncRawMixin,
    mock_resource_config: ResourceConfig,
) -> None:

    kind = "service"
    user_agent_type = UserAgentType.exporter
    raw_entity = [
        {"id": "entity_1", "name": "entity_1", "web_url": "https://example.com"},
    ]
    expected_result = [
        {
            "identifier": "entity_1",
            "blueprint": "service",
            "name": "entity_1",
            "properties": {"url": "https://example.com"},
        },
    ]

    async with event_context(EventType.HTTP_REQUEST, trigger_type="machine") as event:
        # Use patch to mock the method instead of direct assignment
        with patch.object(
            mock_sync_raw_mixin_with_jq_processor.port_app_config_handler,
            "get_port_app_config",
            return_value=PortAppConfig(
                enable_merge_entity=True,
                delete_dependent_entities=True,
                create_missing_related_entities=False,
                resources=[mock_resource_config],
            ),
        ):
            # Ensure the event.port_app_config is set correctly
            event.port_app_config = await mock_sync_raw_mixin_with_jq_processor.port_app_config_handler.get_port_app_config(
                use_cache=False
            )

            def upsert_side_effect(
                entities: list[Entity], user_agent_type: UserAgentType
            ) -> list[Entity]:
                # Simulate returning the passed entities
                return entities

            # Patch the upsert method with the side effect
            with patch.object(
                mock_sync_raw_mixin_with_jq_processor.entities_state_applier,
                "upsert",
                side_effect=upsert_side_effect,
            ):
                # Call the register_raw method
                registered_entities = (
                    await mock_sync_raw_mixin_with_jq_processor.register_raw(
                        kind, raw_entity, user_agent_type
                    )
                )

                # Assert that the registered entities match the expected results
                assert len(registered_entities) == len(expected_result)
                for entity, result in zip(registered_entities, expected_result):
                    assert entity.identifier == result["identifier"]
                    assert entity.blueprint == result["blueprint"]
                    assert entity.properties == result["properties"]


@pytest.mark.asyncio
async def test_unregister_raw(
    mock_sync_raw_mixin_with_jq_processor: SyncRawMixin,
    mock_context: PortOceanContext,
    monkeypatch: pytest.MonkeyPatch,
    mock_resource_config: ResourceConfig,
) -> None:
    kind = "service"
    user_agent_type = UserAgentType.exporter
    raw_entity = [
        {"id": "entity_1", "name": "entity_1", "web_url": "https://example.com"},
    ]
    expected_result = [
        {
            "identifier": "entity_1",
            "blueprint": "service",
            "name": "entity_1",
            "properties": {"url": "https://example.com"},
        },
    ]

    # Set is_saas to False
    monkeypatch.setattr(mock_context.app, "is_saas", lambda: False)

    async with event_context(EventType.HTTP_REQUEST, trigger_type="machine") as event:
        # Use patch to mock the method instead of direct assignment
        with patch.object(
            mock_sync_raw_mixin_with_jq_processor.port_app_config_handler,
            "get_port_app_config",
            return_value=PortAppConfig(
                enable_merge_entity=True,
                delete_dependent_entities=True,
                create_missing_related_entities=False,
                resources=[mock_resource_config],
            ),
        ):
            # Ensure the event.port_app_config is set correctly
            event.port_app_config = await mock_sync_raw_mixin_with_jq_processor.port_app_config_handler.get_port_app_config(
                use_cache=False
            )

            # Call the unregister_raw method
            unregistered_entities = (
                await mock_sync_raw_mixin_with_jq_processor.unregister_raw(
                    kind, raw_entity, user_agent_type
                )
            )

            # Assert that the unregistered entities match the expected results
            assert len(unregistered_entities) == len(expected_result)
            for entity, result in zip(unregistered_entities, expected_result):
                assert entity.identifier == result["identifier"]
                assert entity.blueprint == result["blueprint"]
                assert entity.properties == result["properties"]


@contextmanager
def _raw_kind_lakehouse_patches(
    *,
    mock_sync_raw_mixin_with_jq_processor: SyncRawMixin,
    mock_ocean: Ocean,
    mock_resource_config: ResourceConfig,
    lakehouse_enabled: bool,
    dsp_enabled: bool,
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
                "port_ocean.core.integrations.mixins.utils.is_lakehouse_data_enabled",
                AsyncMock(return_value=lakehouse_enabled),
            )
        )
        stack.enter_context(
            patch(
                "port_ocean.core.integrations.mixins.utils.is_dsp_mode_enabled",
                AsyncMock(return_value=dsp_enabled),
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
async def test_register_raw_lakehouse_and_dsp_on_posts_and_skips_upsert(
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
                lakehouse_enabled=True,
                dsp_enabled=True,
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
async def test_register_raw_dsp_on_raises_when_lakehouse_post_fails(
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
                lakehouse_enabled=True,
                dsp_enabled=True,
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
async def test_register_raw_lakehouse_on_dsp_off_posts_and_upserts(
    mock_sync_raw_mixin_with_jq_processor: SyncRawMixin,
    mock_ocean: Ocean,
    mock_resource_config: ResourceConfig,
) -> None:
    kind = "service"
    raw_entity = [
        {"id": "entity_1", "name": "entity_1", "web_url": "https://example.com"},
    ]
    mock_batch = AsyncMock()

    async with event_context(EventType.HTTP_REQUEST, trigger_type="machine") as event:
        with (
            _raw_kind_lakehouse_patches(
                mock_sync_raw_mixin_with_jq_processor=mock_sync_raw_mixin_with_jq_processor,
                mock_ocean=mock_ocean,
                mock_resource_config=mock_resource_config,
                lakehouse_enabled=True,
                dsp_enabled=False,
                mock_batch=mock_batch,
            ),
            patch.object(
                mock_sync_raw_mixin_with_jq_processor.entities_state_applier,
                "upsert",
                side_effect=lambda entities, user_agent_type: entities,
            ),
        ):
            event.port_app_config = await mock_sync_raw_mixin_with_jq_processor.port_app_config_handler.get_port_app_config(
                use_cache=False
            )
            registered = await mock_sync_raw_mixin_with_jq_processor.register_raw(
                kind, raw_entity, UserAgentType.exporter
            )

    assert len(registered) == 1
    assert registered[0].identifier == "entity_1"
    mock_batch.assert_called_once()
    _, batch = mock_batch.call_args[0]
    assert batch["data"][0]["metadata"]["operation"] == LakehouseOperation.UPSERT


@pytest.mark.asyncio
async def test_register_raw_lakehouse_on_dsp_off_continues_upsert_when_post_fails(
    mock_sync_raw_mixin_with_jq_processor: SyncRawMixin,
    mock_ocean: Ocean,
    mock_resource_config: ResourceConfig,
) -> None:
    """Non-fatal lakehouse failure must not block Ocean-core upsert."""
    kind = "service"
    raw_entity = [
        {"id": "entity_1", "name": "entity_1", "web_url": "https://example.com"},
    ]
    mock_batch = AsyncMock(side_effect=RuntimeError("lakehouse down"))

    async with event_context(EventType.HTTP_REQUEST, trigger_type="machine") as event:
        with (
            _raw_kind_lakehouse_patches(
                mock_sync_raw_mixin_with_jq_processor=mock_sync_raw_mixin_with_jq_processor,
                mock_ocean=mock_ocean,
                mock_resource_config=mock_resource_config,
                lakehouse_enabled=True,
                dsp_enabled=False,
                mock_batch=mock_batch,
            ),
            patch.object(
                mock_sync_raw_mixin_with_jq_processor.entities_state_applier,
                "upsert",
                side_effect=lambda entities, user_agent_type: entities,
            ),
        ):
            event.port_app_config = await mock_sync_raw_mixin_with_jq_processor.port_app_config_handler.get_port_app_config(
                use_cache=False
            )
            registered = await mock_sync_raw_mixin_with_jq_processor.register_raw(
                kind, raw_entity, UserAgentType.exporter
            )

    assert len(registered) == 1
    assert registered[0].identifier == "entity_1"
    mock_batch.assert_called_once()


@pytest.mark.asyncio
async def test_register_raw_lakehouse_off_skips_lakehouse_and_upserts(
    mock_sync_raw_mixin_with_jq_processor: SyncRawMixin,
    mock_ocean: Ocean,
    mock_resource_config: ResourceConfig,
) -> None:
    kind = "service"
    raw_entity = [
        {"id": "entity_1", "name": "entity_1", "web_url": "https://example.com"},
    ]
    mock_batch = AsyncMock()

    async with event_context(EventType.HTTP_REQUEST, trigger_type="machine") as event:
        with (
            _raw_kind_lakehouse_patches(
                mock_sync_raw_mixin_with_jq_processor=mock_sync_raw_mixin_with_jq_processor,
                mock_ocean=mock_ocean,
                mock_resource_config=mock_resource_config,
                lakehouse_enabled=False,
                dsp_enabled=False,
                mock_batch=mock_batch,
            ),
            patch.object(
                mock_sync_raw_mixin_with_jq_processor.entities_state_applier,
                "upsert",
                side_effect=lambda entities, user_agent_type: entities,
            ),
        ):
            event.port_app_config = await mock_sync_raw_mixin_with_jq_processor.port_app_config_handler.get_port_app_config(
                use_cache=False
            )
            registered = await mock_sync_raw_mixin_with_jq_processor.register_raw(
                kind, raw_entity, UserAgentType.exporter
            )

    assert len(registered) == 1
    mock_batch.assert_not_called()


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
            lakehouse_enabled=True,
            dsp_enabled=True,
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
async def test_register_raw_dsp_on_lakehouse_off_does_not_skip_ocean_core(
    mock_sync_raw_mixin_with_jq_processor: SyncRawMixin,
    mock_ocean: Ocean,
    mock_resource_config: ResourceConfig,
) -> None:
    """DSP alone must not skip Ocean-core when lakehouse is disabled."""
    kind = "service"
    raw_entity = [
        {"id": "entity_1", "name": "entity_1", "web_url": "https://example.com"},
    ]
    mock_batch = AsyncMock()

    async with event_context(EventType.HTTP_REQUEST, trigger_type="machine") as event:
        with (
            _raw_kind_lakehouse_patches(
                mock_sync_raw_mixin_with_jq_processor=mock_sync_raw_mixin_with_jq_processor,
                mock_ocean=mock_ocean,
                mock_resource_config=mock_resource_config,
                lakehouse_enabled=False,
                dsp_enabled=True,
                mock_batch=mock_batch,
            ),
            patch.object(
                mock_sync_raw_mixin_with_jq_processor.entities_state_applier,
                "upsert",
                side_effect=lambda entities, user_agent_type: entities,
            ),
        ):
            event.port_app_config = await mock_sync_raw_mixin_with_jq_processor.port_app_config_handler.get_port_app_config(
                use_cache=False
            )
            registered = await mock_sync_raw_mixin_with_jq_processor.register_raw(
                kind, raw_entity, UserAgentType.exporter
            )

    assert len(registered) == 1
    mock_batch.assert_not_called()


@pytest.mark.asyncio
async def test_unregister_raw_lakehouse_and_dsp_on_posts_delete_and_skips(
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
                lakehouse_enabled=True,
                dsp_enabled=True,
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
async def test_unregister_raw_dsp_on_raises_when_lakehouse_post_fails(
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
                lakehouse_enabled=True,
                dsp_enabled=True,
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
async def test_unregister_raw_lakehouse_on_dsp_off_posts_and_deletes(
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
    monkeypatch.setattr(mock_context.app, "is_saas", lambda: False)

    async with event_context(EventType.HTTP_REQUEST, trigger_type="machine") as event:
        with (
            _raw_kind_lakehouse_patches(
                mock_sync_raw_mixin_with_jq_processor=mock_sync_raw_mixin_with_jq_processor,
                mock_ocean=mock_ocean,
                mock_resource_config=mock_resource_config,
                lakehouse_enabled=True,
                dsp_enabled=False,
                mock_batch=mock_batch,
            ),
        ):
            event.port_app_config = await mock_sync_raw_mixin_with_jq_processor.port_app_config_handler.get_port_app_config(
                use_cache=False
            )
            unregistered = await mock_sync_raw_mixin_with_jq_processor.unregister_raw(
                kind, raw_entity, UserAgentType.exporter
            )

    assert len(unregistered) == 1
    assert unregistered[0].identifier == "entity_1"
    mock_batch.assert_called_once()
    _, batch = mock_batch.call_args[0]
    assert batch["data"][0]["metadata"]["operation"] == LakehouseOperation.DELETE


@pytest.mark.asyncio
async def test_unregister_raw_lakehouse_off_skips_lakehouse_and_deletes(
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
    monkeypatch.setattr(mock_context.app, "is_saas", lambda: False)

    async with event_context(EventType.HTTP_REQUEST, trigger_type="machine") as event:
        with (
            _raw_kind_lakehouse_patches(
                mock_sync_raw_mixin_with_jq_processor=mock_sync_raw_mixin_with_jq_processor,
                mock_ocean=mock_ocean,
                mock_resource_config=mock_resource_config,
                lakehouse_enabled=False,
                dsp_enabled=False,
                mock_batch=mock_batch,
            ),
        ):
            event.port_app_config = await mock_sync_raw_mixin_with_jq_processor.port_app_config_handler.get_port_app_config(
                use_cache=False
            )
            unregistered = await mock_sync_raw_mixin_with_jq_processor.unregister_raw(
                kind, raw_entity, UserAgentType.exporter
            )

    assert len(unregistered) == 1
    mock_batch.assert_not_called()


@pytest.mark.asyncio
async def test_map_entities_compared_with_port_no_port_entities_all_entities_are_mapped(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_ocean: Ocean,
    mock_resource_config: ResourceConfig,
) -> None:
    # Setup test data
    entities = [
        create_entity("entity_1", "service", {}, False),
        create_entity("entity_2", "service", {}, False),
    ]

    # Mock port client to return empty list
    mock_ocean.port_client.search_entities.return_value = []  # type: ignore

    # Execute test
    changed_entities = await mock_sync_raw_mixin._map_entities_compared_with_port(
        entities, mock_resource_config, UserAgentType.exporter
    )

    # Verify results
    assert len(changed_entities) == 2
    assert "entity_1" in [e.identifier for e in changed_entities]
    assert "entity_2" in [e.identifier for e in changed_entities]


@pytest.mark.asyncio
async def test_map_entities_compared_with_port_returns_original_entities_when_using_team_search_query(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_resource_config: ResourceConfig,
) -> None:

    team_search_query = {
        "combinator": "and",
        "rules": [{"property": "$team", "operator": "=", "value": "my-team"}],
    }

    entities = [
        create_entity("entity_1", "service", {}, False, team=team_search_query),
        create_entity("entity_2", "service", {}, False, team=team_search_query),
    ]

    changed_entities = await mock_sync_raw_mixin._map_entities_compared_with_port(
        entities, mock_resource_config, UserAgentType.exporter
    )

    assert len(changed_entities) == 2
    assert changed_entities == entities


@pytest.mark.asyncio
async def test_map_entities_compared_with_port_with_existing_entities_only_changed_third_party_entities_are_mapped(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_ocean: Ocean,
    mock_resource_config: ResourceConfig,
) -> None:
    # Setup test data
    third_party_entities = [
        create_entity(
            "entity_1", "service", {"service": "entity_2"}, False
        ),  # Should be in changed (modified)
        create_entity("entity_2", "service", {}, False),  # Should be in changed (new)
    ]
    port_entities = [
        create_entity("entity_1", "service", {}, False),  # Existing but different props
        create_entity("entity_3", "service", {}, False),  # Should be in irrelevant
    ]

    # Mock port client to return our port entities
    mock_ocean.port_client.search_entities.return_value = port_entities  # type: ignore

    changed_entities = await mock_sync_raw_mixin._map_entities_compared_with_port(
        third_party_entities, mock_resource_config, UserAgentType.exporter
    )

    # Verify results
    assert len(changed_entities) == 2
    assert "entity_1" in [e.identifier for e in changed_entities]
    assert "entity_2" in [e.identifier for e in changed_entities]


@pytest.mark.asyncio
async def test_map_entities_compared_with_port_with_multiple_batches_all_batches_are_being_proccessed_to_map(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_ocean: Ocean,
    mock_resource_config: ResourceConfig,
) -> None:
    # Setup test data with 75 entities (should create 2 batches)
    third_party_entities = [
        create_entity(
            f"entity_{i}", "service", {"service_relation": f"service_{i}"}, False
        )
        for i in range(75)
    ]
    port_entities_batch1 = [
        create_entity(f"entity_{i}", "service", {}, False) for i in range(50)
    ]
    port_entities_batch2 = [
        create_entity(f"entity_{i}", "service", {}, False) for i in range(50, 75)
    ]

    # Mock port client to return our port entities in batches
    # Note: The implementation uses ocean.port_client.search_entities (global ocean)
    with patch(
        "port_ocean.core.integrations.mixins.sync_raw.ocean.port_client.search_entities",
        new_callable=AsyncMock,
        side_effect=[port_entities_batch1, port_entities_batch2],
    ) as mock_search_entities:
        # Mock resolve_entities_diff to consume the generator and return all entities
        # This ensures the generator is consumed, triggering the batch calls
        async def mock_resolve_entities_diff_side_effect(
            source_entities: list[Entity],
            target_entities_generator: AsyncGenerator[list[Entity], None],
        ) -> list[Entity]:
            # Consume the generator to trigger batch calls
            async for _ in target_entities_generator:
                pass
            return third_party_entities

        with patch(
            "port_ocean.core.integrations.mixins.sync_raw.resolve_entities_diff",
            side_effect=mock_resolve_entities_diff_side_effect,
        ) as mock_resolve_entities_diff:
            # Execute test
            changed_entities = (
                await mock_sync_raw_mixin._map_entities_compared_with_port(
                    third_party_entities, mock_resource_config, UserAgentType.exporter
                )
            )

            # Verify results
            assert len(changed_entities) == 75
            assert [e.identifier for e in changed_entities] == [
                f"entity_{i}" for i in range(75)
            ]
            assert (
                mock_search_entities.call_count == 2
            )  # Verify two batch calls were made
            assert (
                mock_resolve_entities_diff.call_count == 1
            )  # Verify final diff was calculated once


@dataclass
class EntitySelectorDiff:
    passed: List[Entity]
    failed: List[Entity]

    def _replace(self, **kwargs: Any) -> "EntitySelectorDiff":
        return EntitySelectorDiff(
            **{
                "passed": kwargs.get("passed", self.passed),
                "failed": kwargs.get("failed", self.failed),
            }
        )


@dataclass
class CalculationResult:
    entity_selector_diff: EntitySelectorDiff
    errors: List[Any]
    misconfigurations: List[Any]
    misconfigured_entity_keys: Optional[List[Any]] = None


@pytest.mark.asyncio
async def test_register_resource_raw_no_changes_upsert_not_called_entitiy_is_returned(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config: PortAppConfig,
) -> None:
    entity = Entity(identifier="1", blueprint="service")
    mock_sync_raw_mixin._calculate_raw = AsyncMock(return_value=[CalculationResult(entity_selector_diff=EntitySelectorDiff(passed=[entity], failed=[]), errors=[], misconfigurations=[], misconfigured_entity_keys=[])])  # type: ignore
    mock_sync_raw_mixin._map_entities_compared_with_port = AsyncMock(return_value=([]))  # type: ignore
    mock_sync_raw_mixin.entities_state_applier.upsert = AsyncMock()  # type: ignore

    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(timezone.utc)},
    ) as event:
        event.port_app_config = mock_port_app_config

        # Test execution
        result = await mock_sync_raw_mixin._register_resource_raw(
            mock_port_app_config.resources[0],  # Use the first resource from the config
            [{"some": "data"}],
            UserAgentType.exporter,
        )

        # Assertions
        assert len(result.entity_selector_diff.passed) == 1
        mock_sync_raw_mixin._calculate_raw.assert_called_once()
        mock_sync_raw_mixin.entities_state_applier.upsert.assert_not_called()
        mock_sync_raw_mixin._map_entities_compared_with_port.assert_called_once()


@pytest.mark.asyncio
async def test_register_resource_raw_with_changes_upsert_called_and_entities_are_mapped(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config: PortAppConfig,
) -> None:
    entity = Entity(identifier="1", blueprint="service")
    mock_sync_raw_mixin._calculate_raw = AsyncMock(return_value=[CalculationResult(entity_selector_diff=EntitySelectorDiff(passed=[entity], failed=[]), errors=[], misconfigurations=[], misconfigured_entity_keys=[])])  # type: ignore
    mock_sync_raw_mixin._map_entities_compared_with_port = AsyncMock(return_value=([entity]))  # type: ignore
    mock_sync_raw_mixin.entities_state_applier.upsert = AsyncMock(return_value=[entity])  # type: ignore

    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(timezone.utc)},
    ) as event:
        event.port_app_config = mock_port_app_config

        # Test execution
        result = await mock_sync_raw_mixin._register_resource_raw(
            mock_port_app_config.resources[0],
            [{"some": "data"}],
            UserAgentType.exporter,
        )

        # Assertions
        assert len(result.entity_selector_diff.passed) == 1
        mock_sync_raw_mixin._calculate_raw.assert_called_once()
        mock_sync_raw_mixin.entities_state_applier.upsert.assert_called_once()
        mock_sync_raw_mixin._map_entities_compared_with_port.assert_called_once()


@pytest.mark.asyncio
async def test_register_resource_raw_with_errors(
    mock_sync_raw_mixin: SyncRawMixin, mock_port_app_config: PortAppConfig
) -> None:
    failed_entity = Entity(identifier="1", blueprint="service")
    error = Exception("Test error")
    mock_sync_raw_mixin._calculate_raw = AsyncMock(return_value=[CalculationResult(entity_selector_diff=EntitySelectorDiff(passed=[], failed=[failed_entity]), errors=[error], misconfigurations=[], misconfigured_entity_keys=[])])  # type: ignore
    mock_sync_raw_mixin._map_entities_compared_with_port = AsyncMock(return_value=([]))  # type: ignore
    mock_sync_raw_mixin.entities_state_applier.upsert = AsyncMock()  # type: ignore

    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(timezone.utc)},
    ) as event:
        event.port_app_config = mock_port_app_config

        # Test execution
        result = await mock_sync_raw_mixin._register_resource_raw(
            mock_port_app_config.resources[0],
            [{"some": "data"}],
            UserAgentType.exporter,
        )

        # Assertions
        assert len(result.entity_selector_diff.passed) == 0
        assert len(result.entity_selector_diff.failed) == 1
        assert len(result.errors) == 1
        assert result.errors[0] == error
        mock_sync_raw_mixin._calculate_raw.assert_called_once()
        mock_sync_raw_mixin._map_entities_compared_with_port.assert_called_once()
        mock_sync_raw_mixin.entities_state_applier.upsert.assert_not_called()


@pytest.mark.asyncio
async def test_register_resource_raw_skip_event_type_http_request_upsert_called_and_no_entitites_diff_calculation(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config: PortAppConfig,
    mock_context: PortOceanContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Mock dependencies
    entity = Entity(identifier="1", blueprint="service")
    calculation_result = CalculationResult(
        entity_selector_diff=EntitySelectorDiff(passed=[entity], failed=[]),
        errors=[],
        misconfigurations=[],
        misconfigured_entity_keys=[],
    )
    mock_sync_raw_mixin._calculate_raw = AsyncMock(return_value=[calculation_result])  # type: ignore
    mock_sync_raw_mixin._map_entities_compared_with_port = AsyncMock()  # type: ignore
    mock_sync_raw_mixin.entities_state_applier.upsert = AsyncMock(return_value=[entity])  # type: ignore

    async with event_context(EventType.HTTP_REQUEST, trigger_type="machine") as event:
        event.port_app_config = mock_port_app_config

        # Test execution
        result = await mock_sync_raw_mixin._register_resource_raw(
            mock_port_app_config.resources[0],
            [{"some": "data"}],
            UserAgentType.exporter,
        )

        # Assertions
        assert len(result.entity_selector_diff.passed) == 1
        mock_sync_raw_mixin._calculate_raw.assert_called_once()
        mock_sync_raw_mixin._map_entities_compared_with_port.assert_not_called()
        mock_sync_raw_mixin.entities_state_applier.upsert.assert_called_once()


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

    mock_ocean.metrics.report_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.report_kind_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore
    # Execute
    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(timezone.utc)},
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
    mock_ocean.metrics.report_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.report_kind_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore

    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(timezone.utc)},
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
    mock_ocean.metrics.report_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.report_kind_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore

    with patch(
        "port_ocean.core.integrations.mixins.sync_raw.is_dsp_mode_enabled",
        AsyncMock(return_value=False),
    ):
        result = await mock_sync_raw_mixin.sync_raw_all(
            trigger_type="machine",
            user_agent_type=UserAgentType.exporter,
        )

    assert result is True
    mock_sync_raw_mixin._get_resource_raw_results.assert_not_called()
    mock_ocean.metrics.report_sync_metrics.assert_called_once_with(
        kinds=[MetricResourceKind.RUNTIME],
        dsp_enabled=False,
    )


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
    mock_ocean.metrics.report_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.report_kind_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.config.integration.identifier = "integration-id"
    mock_ocean.config.integration.type = "integration-type"

    lifecycle_client = MagicMock()
    lifecycle_client.notify_resync_started = AsyncMock()
    lifecycle_client.notify_resync_finished = AsyncMock()
    lifecycle_client.notify_resync_failed = AsyncMock()
    lifecycle_client.notify_resync_aborted = AsyncMock()
    mock_ocean.lifecycle_client = lifecycle_client

    with patch(
        "port_ocean.core.integrations.mixins.sync_raw.is_dsp_mode_enabled",
        AsyncMock(return_value=True),
    ):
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
async def test_on_resync_complete_hooks_are_called_on_success(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config: PortAppConfig,
    mock_ocean: Ocean,
) -> None:
    # Setup
    resync_complete_called = False

    async def on_resync_complete() -> None:
        nonlocal resync_complete_called
        resync_complete_called = True

    mock_sync_raw_mixin.on_resync_complete(on_resync_complete)
    mock_ocean.port_client.search_entities.return_value = []  # type: ignore
    mock_sync_raw_mixin._get_resource_raw_results = AsyncMock(return_value=([], []))  # type: ignore
    mock_ocean.metrics.report_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.report_kind_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore

    # Execute
    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(timezone.utc)},
    ) as event:
        event.port_app_config = mock_port_app_config
        await mock_sync_raw_mixin.sync_raw_all(
            trigger_type="machine",
            user_agent_type=UserAgentType.exporter,
        )

    # Verify
    assert resync_complete_called, "on_resync_complete hook was not called"


@pytest.mark.asyncio
async def test_on_resync_complete_hooks_not_called_on_error(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config: PortAppConfig,
) -> None:
    # Setup
    resync_complete_called = False

    async def on_resync_complete() -> None:
        nonlocal resync_complete_called
        resync_complete_called = True

    mock_sync_raw_mixin.on_resync_complete(on_resync_complete)
    mock_sync_raw_mixin._get_resource_raw_results.side_effect = Exception("Test error")  # type: ignore

    # Execute
    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(timezone.utc)},
    ) as event:
        event.port_app_config = mock_port_app_config
        result = await mock_sync_raw_mixin.sync_raw_all(
            trigger_type="machine",
            user_agent_type=UserAgentType.exporter,
        )

    # Verify
    assert result is False
    assert (
        not resync_complete_called
    ), "on_resync_complete hook should not have been called on error"


@pytest.mark.asyncio
async def test_multiple_on_resync_start_on_resync_complete_hooks_called_in_order(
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

    async def on_resync_complete1() -> None:
        call_order.append("on_resync_complete1")

    async def on_resync_complete2() -> None:
        call_order.append("on_resync_complete2")

    mock_sync_raw_mixin.on_resync_start(on_resync_start1)
    mock_sync_raw_mixin.on_resync_start(on_resync_start2)
    mock_sync_raw_mixin.on_resync_complete(on_resync_complete1)
    mock_sync_raw_mixin.on_resync_complete(on_resync_complete2)
    mock_ocean.port_client.search_entities.return_value = []  # type: ignore
    mock_sync_raw_mixin._get_resource_raw_results = AsyncMock(return_value=([], []))  # type: ignore

    mock_ocean.metrics.report_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.report_kind_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore
    # Execute
    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(timezone.utc)},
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
        "on_resync_complete1",
        "on_resync_complete2",
    ], "Hooks were not called in the correct order"


@pytest.mark.asyncio
async def test_kind_examples_sent_before_transformation_even_when_mapping_fails(
    mock_sync_raw_mixin_with_jq_processor: SyncRawMixin,
    mock_ocean: Ocean,
) -> None:
    """
    Integration test: Verify that kind examples are sent BEFORE transformation,
    so users can see raw data even when the mapping completely fails.

    Scenario:
    - Raw data has users with 'name' and 'email' fields
    - Mapping tries to use '.nonexistent_field' as identifier (doesn't exist)
    - Transformation should fail (no valid entities created)
    - BUT examples should already be sent to Port by the extraction wrapper
    """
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
        attributes={"resync_start_time": datetime.now(timezone.utc)},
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

        # Call _register_resource_raw which will process the data after examples were sent
        result = await mock_sync_raw_mixin_with_jq_processor._register_resource_raw(
            broken_resource_config,
            cast(list[dict[Any, Any]], extracted_results),
            UserAgentType.exporter,
        )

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

        # Verify transformation failed (no entities created because .nonexistent_field doesn't exist)
        assert (
            len(result.entity_selector_diff.passed) == 0
        ), "No entities should pass because identifier mapping failed"

        # Verify misconfigurations were detected
        assert (
            "identifier" in result.misconfigured_entity_keys
        ), "Should report identifier as misconfigured"


@pytest.mark.asyncio
async def test_on_resync_start_hook_error_prevents_resync(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config: PortAppConfig,
    mock_ocean: Ocean,
) -> None:
    # Setup
    resync_complete_called = False
    resync_proceeded = False

    async def on_resync_start() -> None:
        raise Exception("Before resync error")

    async def on_resync_complete() -> None:
        nonlocal resync_complete_called
        resync_complete_called = True

    mock_sync_raw_mixin.on_resync_start(on_resync_start)
    mock_sync_raw_mixin.on_resync_complete(on_resync_complete)
    mock_ocean.metrics.report_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.report_kind_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore
    original_get_resource_raw_results = mock_sync_raw_mixin._get_resource_raw_results

    async def track_resync(*args: Any, **kwargs: Any) -> Any:
        nonlocal resync_proceeded
        resync_proceeded = True
        return await original_get_resource_raw_results(*args, **kwargs)

    mock_sync_raw_mixin._get_resource_raw_results = track_resync  # type: ignore

    # Execute
    async with event_context(
        EventType.RESYNC,
        trigger_type="machine",
        attributes={"resync_start_time": datetime.now(timezone.utc)},
    ) as event:
        event.port_app_config = mock_port_app_config
        with pytest.raises(Exception, match="Before resync error"):
            await mock_sync_raw_mixin.sync_raw_all(
                trigger_type="machine",
                user_agent_type=UserAgentType.exporter,
            )

    # Verify
    assert (
        not resync_proceeded
    ), "Resync should not have proceeded after before_resync hook error"
    assert (
        not resync_complete_called
    ), "on_resync_complete hook should not have been called after error"


@pytest.mark.asyncio
async def test_reconciliation_search_entities_uses_resync_start_time_filter(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_ocean: Ocean,
) -> None:
    """Reconciliation must fetch entities from Port before resync_start_time.

    This guards against the race where live events create/update entities during a resync:
    those entities have updatedAt after resync_start_time and must be excluded from the
    delete diff so they are not incorrectly deleted.
    """

    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> "FixedDatetime":
            return cls(2026, 3, 3, 12, 0, 0, tzinfo=tz)

    resync_start_time = FixedDatetime(2026, 3, 3, 12, 0, 0, tzinfo=timezone.utc)
    mock_ocean.port_client.search_entities = AsyncMock(return_value=[])  # type: ignore
    mock_sync_raw_mixin.sort_and_upsert_failed_entities = AsyncMock()  # type: ignore

    with patch("port_ocean.core.integrations.mixins.sync_raw.datetime", FixedDatetime):
        await mock_sync_raw_mixin.sync_raw_all()

    mock_ocean.port_client.search_entities.assert_called_once()
    call_args = mock_ocean.port_client.search_entities.call_args
    assert call_args.kwargs["before"] == resync_start_time.isoformat()


# ---------------------------------------------------------------------------
# ETL phase context tests (PR: ocean logging standardization)
# ---------------------------------------------------------------------------


def _capture_loguru_extras() -> tuple[list[dict[str, Any]], int]:
    """Add a loguru sink that captures record extras. Returns (records_list, sink_id)."""
    records: list[dict[str, Any]] = []
    sink_id = logger.add(lambda msg: records.append(dict(msg.record["extra"])))
    return records, sink_id


@pytest.mark.asyncio
async def test_register_resource_raw_sets_transform_etl_phase_in_logger_context(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config: PortAppConfig,
) -> None:
    entity = Entity(identifier="1", blueprint="service")
    mock_sync_raw_mixin._calculate_raw = AsyncMock(  # type: ignore
        return_value=[
            CalculationResult(
                entity_selector_diff=EntitySelectorDiff(passed=[entity], failed=[]),
                errors=[],
                misconfigurations=[],
                misconfigured_entity_keys=[],
            )
        ]
    )
    mock_sync_raw_mixin._map_entities_compared_with_port = AsyncMock(return_value=[])  # type: ignore
    mock_sync_raw_mixin.entities_state_applier.upsert = AsyncMock(return_value=[])  # type: ignore

    records, sink_id = _capture_loguru_extras()
    try:
        async with event_context(EventType.RESYNC, trigger_type="machine") as event:
            event.port_app_config = mock_port_app_config
            await mock_sync_raw_mixin._register_resource_raw(
                mock_port_app_config.resources[0],
                [{"some": "data"}],
                UserAgentType.exporter,
                batch_index=3,
            )
    finally:
        logger.remove(sink_id)

    transform_records = [r for r in records if r.get("etl_phase") == ETLPhase.TRANSFORM]
    load_records = [r for r in records if r.get("etl_phase") == ETLPhase.LOAD]

    assert (
        len(transform_records) >= 2
    ), "Expected at least 2 logs with etl_phase=transform"
    assert len(load_records) >= 2, "Expected at least 2 logs with etl_phase=load"


@pytest.mark.asyncio
async def test_register_resource_raw_batch_number_appears_in_log_extras(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config: PortAppConfig,
) -> None:
    entity = Entity(identifier="1", blueprint="service")
    mock_sync_raw_mixin._calculate_raw = AsyncMock(  # type: ignore
        return_value=[
            CalculationResult(
                entity_selector_diff=EntitySelectorDiff(passed=[entity], failed=[]),
                errors=[],
                misconfigurations=[],
                misconfigured_entity_keys=[],
            )
        ]
    )
    mock_sync_raw_mixin._map_entities_compared_with_port = AsyncMock(return_value=[])  # type: ignore
    mock_sync_raw_mixin.entities_state_applier.upsert = AsyncMock(return_value=[])  # type: ignore

    records, sink_id = _capture_loguru_extras()
    try:
        async with event_context(EventType.RESYNC, trigger_type="machine") as event:
            event.port_app_config = mock_port_app_config
            await mock_sync_raw_mixin._register_resource_raw(
                mock_port_app_config.resources[0],
                [{"some": "data"}],
                UserAgentType.exporter,
                batch_index=5,
            )
    finally:
        logger.remove(sink_id)

    records_with_batch = [r for r in records if r.get("batch_index") == 5]
    assert (
        len(records_with_batch) >= 1
    ), "Expected at least one log record with batch_index=5"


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
    mock_sync_raw_mixin._lakehouse_data_enabled = AsyncMock(return_value=False)  # type: ignore
    calc_result = MagicMock()
    calc_result.errors = []
    calc_result.entity_selector_diff = MagicMock()
    calc_result.entity_selector_diff.passed = []
    calc_result.number_of_transformed_entities = 0
    mock_sync_raw_mixin._register_resource_raw = AsyncMock(return_value=calc_result)  # type: ignore
    mock_ocean.metrics.set_metric = MagicMock()  # type: ignore
    mock_ocean.metrics.inc_metric = MagicMock()  # type: ignore

    records, sink_id = _capture_loguru_extras()
    try:
        async with event_context(EventType.RESYNC, trigger_type="machine") as event:
            event.port_app_config = mock_port_app_config
            async with resource_context(mock_resource_config, 0):
                await mock_sync_raw_mixin._register_in_batches(
                    mock_resource_config, UserAgentType.exporter, index=0
                )
    finally:
        logger.remove(sink_id)

    extract_records = [r for r in records if r.get("etl_phase") == ETLPhase.EXTRACT]
    assert len(extract_records) >= 2, "Expected at least 2 logs with etl_phase=extract"


@pytest.mark.asyncio
async def test_register_in_batches_passes_extract_duration_to_lakehouse_for_sync_results(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_resource_config: ResourceConfig,
    mock_port_app_config: PortAppConfig,
    mock_ocean: Ocean,
) -> None:
    from port_ocean.context.resource import resource_context

    mock_sync_raw_mixin._get_resource_raw_results = AsyncMock(  # type: ignore
        return_value=([{"id": "1"}, {"id": "2"}], [])
    )
    mock_sync_raw_mixin._register_resource_raw = AsyncMock()  # type: ignore
    mock_buffer = MagicMock()
    mock_buffer.add = AsyncMock()
    mock_buffer.flush = AsyncMock()

    with (
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.is_dsp_mode_enabled",
            AsyncMock(return_value=True),
        ),
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.is_lakehouse_data_enabled",
            AsyncMock(return_value=True),
        ),
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.LakehouseBuffer",
            return_value=mock_buffer,
        ),
    ):
        async with event_context(EventType.RESYNC, trigger_type="machine") as event:
            event.port_app_config = mock_port_app_config
            async with resource_context(mock_resource_config, 0):
                await mock_sync_raw_mixin._register_in_batches(
                    mock_resource_config,
                    UserAgentType.exporter,
                    index=0,
                    dsp_enabled=True,
                )

    mock_buffer.add.assert_awaited_once()
    assert mock_buffer.add.await_args.kwargs["extract_duration_sec"] >= 0
    mock_buffer.flush.assert_awaited_once()
    mock_sync_raw_mixin._register_resource_raw.assert_not_awaited()


@pytest.mark.asyncio
async def test_register_in_batches_passes_extract_duration_per_generator_yield(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_resource_config: ResourceConfig,
    mock_port_app_config: PortAppConfig,
    mock_ocean: Ocean,
) -> None:
    from port_ocean.context.resource import resource_context

    async def generator() -> AsyncGenerator[list[dict[str, str]], None]:
        yield [{"id": "1"}]
        yield [{"id": "2"}, {"id": "3"}]

    mock_sync_raw_mixin._get_resource_raw_results = AsyncMock(  # type: ignore
        return_value=([generator()], [])
    )
    mock_sync_raw_mixin._register_resource_raw = AsyncMock()  # type: ignore
    mock_buffer = MagicMock()
    mock_buffer.add = AsyncMock()
    mock_buffer.flush = AsyncMock()

    with (
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.is_dsp_mode_enabled",
            AsyncMock(return_value=True),
        ),
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.is_lakehouse_data_enabled",
            AsyncMock(return_value=True),
        ),
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.LakehouseBuffer",
            return_value=mock_buffer,
        ),
    ):
        async with event_context(
            EventType.INCREMENTAL_RESYNC, trigger_type="machine"
        ) as event:
            event.port_app_config = mock_port_app_config
            async with resource_context(mock_resource_config, 0):
                await mock_sync_raw_mixin._register_in_batches(
                    mock_resource_config,
                    UserAgentType.exporter,
                    index=0,
                    dsp_enabled=True,
                )

    assert mock_buffer.add.await_count == 2
    for call in mock_buffer.add.await_args_list:
        assert call.kwargs["extract_duration_sec"] >= 0
    mock_buffer.flush.assert_awaited_once()


@pytest.mark.asyncio
async def test_register_in_batches_skips_lakehouse_when_disabled(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_resource_config: ResourceConfig,
    mock_port_app_config: PortAppConfig,
    mock_ocean: Ocean,
) -> None:
    from port_ocean.context.resource import resource_context

    mock_sync_raw_mixin._get_resource_raw_results = AsyncMock(  # type: ignore
        return_value=([{"id": "1"}], [])
    )
    calc_result = MagicMock()
    calc_result.errors = []
    calc_result.entity_selector_diff = MagicMock()
    calc_result.entity_selector_diff.passed = []
    calc_result.number_of_transformed_entities = 0
    mock_sync_raw_mixin._register_resource_raw = AsyncMock(return_value=calc_result)  # type: ignore
    mock_ocean.metrics.set_metric = MagicMock()  # type: ignore
    mock_ocean.metrics.inc_metric = MagicMock()  # type: ignore

    with (
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.is_dsp_mode_enabled",
            AsyncMock(return_value=False),
        ),
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.is_lakehouse_data_enabled",
            AsyncMock(return_value=False),
        ),
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.LakehouseBuffer",
        ) as mock_lakehouse_buffer_cls,
    ):
        async with event_context(EventType.RESYNC, trigger_type="machine") as event:
            event.port_app_config = mock_port_app_config
            async with resource_context(mock_resource_config, 0):
                await mock_sync_raw_mixin._register_in_batches(
                    mock_resource_config,
                    UserAgentType.exporter,
                    index=0,
                    dsp_enabled=False,
                )

    mock_lakehouse_buffer_cls.assert_not_called()


@pytest.mark.asyncio
async def test_resync_reconciliation_sets_reconciliation_etl_phase_in_logger_context(
    mock_sync_raw_mixin: SyncRawMixin,
    mock_port_app_config: PortAppConfig,
    mock_ocean: Ocean,
) -> None:
    mock_sync_raw_mixin.sort_and_upsert_failed_entities = AsyncMock()  # type: ignore
    mock_ocean.port_client.search_entities = AsyncMock(return_value=[])  # type: ignore
    mock_sync_raw_mixin.entities_state_applier.delete_diff = AsyncMock()  # type: ignore

    records, sink_id = _capture_loguru_extras()
    try:
        async with event_context(EventType.RESYNC, trigger_type="machine") as event:
            event.port_app_config = mock_port_app_config
            await mock_sync_raw_mixin._resync_reconciliation(
                creation_results=[],
                did_fetched_current_state=True,
                user_agent_type=UserAgentType.exporter,
                app_config=mock_port_app_config,
            )
    finally:
        logger.remove(sink_id)

    reconciliation_records = [
        r for r in records if r.get("etl_phase") == ETLPhase.RECONCILIATION
    ]
    assert (
        len(reconciliation_records) >= 1
    ), "Expected at least 1 log with etl_phase=reconciliation"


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
    mock_ocean.metrics.report_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.report_kind_sync_metrics = AsyncMock(  # type: ignore
        side_effect=capture_kind_report
    )
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.port_client.search_entities = AsyncMock(return_value=[])  # type: ignore

    with (
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.is_dsp_mode_enabled",
            AsyncMock(return_value=False),
        ),
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.is_lakehouse_data_enabled",
            AsyncMock(return_value=False),
        ),
    ):
        async with event_context(
            EventType.RESYNC,
            trigger_type="machine",
            attributes={"resync_start_time": datetime.now(timezone.utc)},
        ) as event:
            event.port_app_config = mock_port_app_config
            await mock_sync_raw_mixin.sync_raw_all(
                trigger_type="machine",
                user_agent_type=UserAgentType.exporter,
            )

    assert mock_ocean.metrics.report_kind_sync_metrics.await_count >= 1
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
    mock_ocean.metrics.report_kind_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore

    with (
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.is_dsp_mode_enabled",
            AsyncMock(return_value=False),
        ),
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.is_lakehouse_data_enabled",
            AsyncMock(return_value=False),
        ),
    ):
        async with event_context(
            EventType.RESYNC,
            trigger_type="machine",
            attributes={"resync_start_time": datetime.now(timezone.utc)},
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
    mock_ocean.metrics.report_kind_sync_metrics = AsyncMock(return_value=None)  # type: ignore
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

    with patch(
        "port_ocean.core.integrations.mixins.sync_raw.is_dsp_mode_enabled",
        AsyncMock(return_value=True),
    ):
        async with event_context(
            EventType.RESYNC,
            trigger_type="machine",
            attributes={"resync_start_time": datetime.now(timezone.utc)},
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
    mock_ocean.metrics.report_kind_sync_metrics = AsyncMock(return_value=None)  # type: ignore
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

    with patch(
        "port_ocean.core.integrations.mixins.sync_raw.is_dsp_mode_enabled",
        AsyncMock(return_value=True),
    ):
        async with event_context(
            EventType.RESYNC,
            trigger_type="machine",
            attributes={"resync_start_time": datetime.now(timezone.utc)},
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

    with patch(
        "port_ocean.core.integrations.mixins.sync_raw.is_dsp_mode_enabled",
        AsyncMock(return_value=True),
    ):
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

    with (
        patch(
            "port_ocean.core.integrations.mixins.sync_raw.is_dsp_mode_enabled",
            AsyncMock(return_value=True),
        ),
        pytest.raises(asyncio.CancelledError),
    ):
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
    mock_ocean.metrics.report_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.report_kind_sync_metrics = AsyncMock(return_value=None)  # type: ignore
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

    with patch(
        "port_ocean.core.integrations.mixins.sync_raw.is_dsp_mode_enabled",
        AsyncMock(return_value=True),
    ):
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
            attributes={"resync_start_time": datetime.now(timezone.utc)},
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
    mock_ocean.metrics.report_sync_metrics = AsyncMock(return_value=None)  # type: ignore
    mock_ocean.metrics.report_kind_sync_metrics = AsyncMock(return_value=None)  # type: ignore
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

    with patch(
        "port_ocean.core.integrations.mixins.sync_raw.is_dsp_mode_enabled",
        AsyncMock(return_value=True),
    ):
        async with event_context(
            EventType.RESYNC,
            trigger_type="machine",
            attributes={"resync_start_time": datetime.now(timezone.utc)},
        ) as event:
            event.port_app_config = mock_port_app_config
            result = await mock_sync_raw_mixin.sync_raw_all(
                trigger_type="machine",
                user_agent_type=UserAgentType.exporter,
            )

    assert result is True
    assert clear_cache.await_count == 2
    assert clear_blueprint_cache.call_count == 2
