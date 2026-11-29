import asyncio
import time
from datetime import datetime, timedelta, timezone
from graphlib import CycleError
import inspect
import typing
from typing import AsyncGenerator, Callable, Awaitable, Any, cast
import httpx
import json
from loguru import logger
from port_ocean.clients.dsp.lifecycle import GranularityType, SyncType
from port_ocean.clients.port.types import UserAgentType
from port_ocean.context.event import TriggerType, event_context, EventType, event
from port_ocean.context.metric_resource import metric_resource_context
from port_ocean.context.ocean import ocean
from port_ocean.context.resource import resource_context
from port_ocean.context import resource
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.integrations.mixins import HandlerMixin, EventsMixin
from port_ocean.core.integrations.mixins.lakehouse_buffer import LakehouseBuffer
from port_ocean.core.integrations.mixins.utils import (
    FetchUnit,
    build_lakehouse_data_entry,
    group_resources_for_fetch,
    is_dsp_mode_enabled,
    is_lakehouse_data_enabled,
    post_raw_to_lakehouse_and_should_skip_ocean_core,
    raw_kind_resource_mappings,
    selector_hash_from_resource,
    start_kind_tracking,
    stop_kind_tracking,
    unsupported_kind_response,
    resync_generator_wrapper,
    resync_function_wrapper,
)
from port_ocean.core.models import (
    Entity,
    LakehouseDataEntryMetadata,
    LakehouseEventType,
    LakehouseOperation,
)
from port_ocean.core.ocean_types import (
    RAW_RESULT,
    RESYNC_RESULT,
    RawEntityDiff,
    ASYNC_GENERATOR_RESYNC_TYPE,
    RAW_ITEM,
    CalculationResult,
    ETLPhase,
)
from port_ocean.core.utils.utils import (
    resolve_entities_diff,
    zip_and_sum,
    gather_and_split_errors_from_results,
)
from port_ocean.core.incremental.cursor_context import with_active_incremental_cursor
from port_ocean.core.incremental.cursor_store import CursorStore
from port_ocean.exceptions.core import (
    OceanAbortException,
)
from port_ocean.helpers.metric.metric import (
    MetricResourceKind,
    SyncState,
    MetricType,
    MetricPhase,
)
from port_ocean.helpers.metric.utils import TimeMetric, TimeMetricWithResourceKind
from port_ocean.helpers.monitor.monitor import start_monitoring, stop_monitoring

SEND_RAW_DATA_EXAMPLES_AMOUNT = 5
LIFECYCLE_ABORT_POLL_INTERVAL_SECONDS = 10


def _kind_failure_error_message(errors: list[Exception]) -> str | None:
    """Build a user-facing extract failure message for a failed kind.

    Resync generators wrap leaf failures in ExceptionGroup / OceanAbortException.
    Prefer the leaf ``__cause__`` (the real extract error) so the Event Log and
    Explain AI show something actionable instead of the ExceptionGroup summary.
    """
    if not errors:
        return None

    def leaves(exc: BaseException) -> list[BaseException]:
        if isinstance(exc, BaseExceptionGroup):
            out: list[BaseException] = []
            for sub in exc.exceptions:
                out.extend(leaves(sub))
            return out
        return [exc]

    messages: list[str] = []
    seen: set[str] = set()
    for err in errors:
        for leaf in leaves(err):
            root = leaf.__cause__ if leaf.__cause__ is not None else leaf
            msg = str(root).strip()
            if msg and msg not in seen:
                seen.add(msg)
                messages.append(msg)
    if not messages:
        return str(errors[0])
    return "; ".join(messages)


def _log_kind_fetch_failure(kind_identifier: str, errors: list[Exception]) -> None:
    """Write the kind's extract error to the integration Event Log.

    Fetch has no entities, so this ERROR extract log (with ``kind_identifier`` and
    the resync id as ``event_id`` from the logger context) is the source for the
    sync-status fetch failures UI and Explain AI. Do not flag ``failed_entity``.
    """
    message = _kind_failure_error_message(errors) or "kind terminal failure"
    with logger.contextualize(
        etl_phase=ETLPhase.EXTRACT,
        kind_identifier=kind_identifier,
    ):
        logger.error(f"Fetch failed: {message}")


def system_blueprint_requested(resync_args: dict[Any, Any] | None) -> bool:
    """A resync exports system-blueprint resources only when it asks for them."""
    if not resync_args:
        return False
    value = resync_args.get(
        "systemBlueprint", resync_args.get("system_blueprint", False)
    )
    return value is True


def resources_for_resync(
    resources: list[Any], system_blueprint: bool
) -> list[tuple[int, Any]]:
    """Config slots to export. systemBlueprint resources stay out unless this resync asked."""
    return [
        (index, resource)
        for index, resource in enumerate(resources)
        if system_blueprint or not getattr(resource, "system_blueprint", False)
    ]


class SyncRawMixin(HandlerMixin, EventsMixin):
    """Mixin class for synchronization of raw constructed entities.

    This mixin class extends the functionality of HandlerMixin and EventsMixin to provide methods for registering,
    unregistering, updating, and syncing raw entities' state changes.

    Note:
        Raw entities are entities with a more primitive structure, usually fetched directly from a resource.
    """

    def __init__(self) -> None:
        HandlerMixin.__init__(self)
        EventsMixin.__init__(self)

    async def _on_resync(self, kind: str) -> RAW_RESULT:
        raise NotImplementedError("on_resync must be implemented")

    async def _get_resource_raw_results(
        self,
        resource_config: ResourceConfig,
        send_raw_data_examples_amount: int = 0,
    ) -> tuple[RESYNC_RESULT, list[Exception]]:
        logger.info(f"Fetching {resource_config.kind} resync results")

        is_incremental = event.event_type == EventType.INCREMENTAL_RESYNC
        event_mapping = (
            self.event_strategy.incremental
            if is_incremental
            else self.event_strategy.resync
        )

        if not (event_mapping.get(resource_config.kind) or event_mapping.get(None)):
            return unsupported_kind_response(
                resource_config.kind,
                cast(list[str], list(event_mapping.keys())),
            )

        fns = self._collect_resync_functions(resource_config, event_mapping)
        logger.info(f"Found {len(fns)} resync functions for {resource_config.kind}")

        results, errors = await self._execute_resync_tasks(
            fns, resource_config, send_raw_data_examples_amount
        )

        return results, errors

    def _collect_resync_functions(
        self,
        resource_config: ResourceConfig,
        event_mapping: dict[str | None, list[Callable[[str], Awaitable[RAW_RESULT]]]],
    ) -> list[Callable[[str], Awaitable[RAW_RESULT]]]:
        fns = [
            *event_mapping[resource_config.kind],
            *event_mapping[None],
        ]

        if self.__class__._on_resync != SyncRawMixin._on_resync:
            fns.append(self._on_resync)

        return fns

    async def _execute_resync_tasks(
        self,
        fns: list[Callable[[str], Awaitable[RAW_RESULT]]],
        resource_config: ResourceConfig,
        send_raw_data_examples_amount: int = 0,
    ) -> tuple[RESYNC_RESULT, list[RAW_RESULT | Exception]]:
        tasks = []
        results = []
        for task in fns:
            if inspect.isasyncgenfunction(task):
                logger.info(
                    f"Found async generator function for {resource_config.kind} name: {task.__qualname__}"
                )
                results.append(
                    resync_generator_wrapper(
                        task,
                        resource_config.kind,
                        resource_config.port.items_to_parse_name,
                        resource_config.port.items_to_parse,
                        resource_config.port.items_to_parse_top_level_transform,
                        send_raw_data_examples_amount=send_raw_data_examples_amount,
                    )
                )
            else:
                logger.info(
                    f"Found sync function for {resource_config.kind} name: {task.__qualname__}"
                )
                task = typing.cast(Callable[[str], Awaitable[RAW_RESULT]], task)
                tasks.append(
                    resync_function_wrapper(
                        task,
                        resource_config.kind,
                        send_raw_data_examples_amount=send_raw_data_examples_amount,
                    )
                )

        logger.info(
            f"Found {len(tasks) + len(results)} resync tasks for {resource_config.kind}"
        )
        successful_results, errors = await gather_and_split_errors_from_results(tasks)
        results.extend(
            sum(
                successful_results,
                [],
            )
        )

        logger.info(
            f"Triggered {len(tasks)} tasks for {resource_config.kind}, failed: {len(errors)}"
        )

        return results, errors

    async def _calculate_raw(
        self,
        raw_diff: list[tuple[ResourceConfig, list[RAW_ITEM]]],
        parse_all: bool = False,
    ) -> list[CalculationResult]:
        return await asyncio.gather(
            *(
                self.entity_processor.parse_items(mapping, results, parse_all)
                for mapping, results in raw_diff
            )
        )

    def _construct_search_query_for_entities(self, entities: list[Entity]) -> dict:
        """Create a query to search for entities by their identifiers.

        Args:
            entities (list[Entity]): List of entities to search for.

        Returns:
            dict: Query structure for searching entities by identifier and blueprint.
        """
        return {
            "combinator": "and",
            "rules": [
                {
                    "property": "$identifier",
                    "operator": "in",
                    "value": [entity.identifier for entity in entities],
                },
                {
                    "property": "$blueprint",
                    "operator": "=",
                    "value": entities[0].blueprint,
                },
            ],
        }

    async def _map_entities_compared_with_port(
        self,
        entities: list[Entity],
        resource: ResourceConfig,
        user_agent_type: UserAgentType,
    ) -> list[Entity]:
        if not entities:
            return []

        if (
            entities[0].is_using_search_identifier
            or entities[0].is_using_search_relation
        ):
            return entities

        MIN_ENTITIES_TO_MAP = 10
        if len(entities) <= MIN_ENTITIES_TO_MAP:
            return entities

        BATCH_SIZE = 50

        async def async_generator_target_entities(
            _entities: list[Entity],
        ) -> AsyncGenerator[list[Entity], None]:
            # fetch entities from port in batches
            logger.info(
                "Fetching entities from port in batches for diff calculation, using non paginated api",
                batch_size=BATCH_SIZE,
            )
            for start_index in range(0, len(_entities), BATCH_SIZE):
                entities_batch = _entities[start_index : start_index + BATCH_SIZE]
                batch_results = await self._fetch_entities_batch_from_port(
                    entities_batch, resource, user_agent_type
                )
                yield batch_results

        return await resolve_entities_diff(
            entities, async_generator_target_entities(entities)
        )

    async def _fetch_entities_batch_from_port(
        self,
        entities_batch: list[Entity],
        resource: ResourceConfig,
        user_agent_type: UserAgentType,
    ) -> list[Entity]:
        query = self._construct_search_query_for_entities(entities_batch)
        return await ocean.port_client.search_entities(
            user_agent_type,
            parameters_to_include=["blueprint", "identifier"]
            + (["title"] if resource.port.entity.mappings.title is not None else [])
            + (["team"] if resource.port.entity.mappings.team is not None else [])
            + [
                f"properties.{prop}"
                for prop in resource.port.entity.mappings.properties
            ]
            + [
                f"relations.{relation}"
                for relation in resource.port.entity.mappings.relations
            ],
            query=query,
        )

    async def _register_resource_raw(
        self,
        resource: ResourceConfig,
        results: list[dict[Any, Any]],
        user_agent_type: UserAgentType,
        parse_all: bool = False,
        batch_index: int = 1,
    ) -> CalculationResult:
        with logger.contextualize(etl_phase=ETLPhase.TRANSFORM):
            logger.info(
                "Starting transform phase",
                batch_index=batch_index,
                raw_items=len(results),
            )
            objects_diff = await self._calculate_raw([(resource, results)], parse_all)
            entities_transformed = len(objects_diff[0].entity_selector_diff.passed)
            entities_failed = len(objects_diff[0].entity_selector_diff.failed)
            logger.info(
                "Transform phase complete",
                batch_index=batch_index,
                entities_transformed=entities_transformed,
                entities_failed=entities_failed,
            )

        ocean.metrics.inc_metric(
            name=MetricType.OBJECT_COUNT_NAME,
            labels=[
                ocean.metrics.current_resource_kind(),
                MetricPhase.TRANSFORM,
                MetricPhase.TransformResult.FAILED,
            ],
            value=entities_failed,
        )

        with logger.contextualize(etl_phase=ETLPhase.LOAD):
            logger.info(
                "Starting load phase",
                batch_index=batch_index,
                entities_to_load=entities_transformed,
            )
            modified_objects = []

            if event.event_type == EventType.RESYNC:
                try:
                    changed_entities = await self._map_entities_compared_with_port(
                        objects_diff[0].entity_selector_diff.passed,
                        resource,
                        user_agent_type,
                    )
                    if changed_entities:
                        logger.info(
                            "Upserting changed entities",
                            changed_entities=len(changed_entities),
                            total_entities=len(
                                objects_diff[0].entity_selector_diff.passed
                            ),
                        )
                        ocean.metrics.inc_metric(
                            name=MetricType.OBJECT_COUNT_NAME,
                            labels=[
                                ocean.metrics.current_resource_kind(),
                                MetricPhase.LOAD,
                                MetricPhase.LoadResult.SKIPPED,
                            ],
                            value=len(objects_diff[0].entity_selector_diff.passed)
                            - len(changed_entities),
                        )
                        await self.entities_state_applier.upsert(
                            changed_entities, user_agent_type
                        )

                    else:
                        logger.info(
                            "Entities in batch didn't change since last sync, skipping",
                            total_entities=len(
                                objects_diff[0].entity_selector_diff.passed
                            ),
                        )
                        ocean.metrics.inc_metric(
                            name=MetricType.OBJECT_COUNT_NAME,
                            labels=[
                                ocean.metrics.current_resource_kind(),
                                MetricPhase.LOAD,
                                MetricPhase.LoadResult.SKIPPED,
                            ],
                            value=len(objects_diff[0].entity_selector_diff.passed),
                        )
                    modified_objects = [
                        ocean.port_client._reduce_entity(entity)
                        for entity in objects_diff[0].entity_selector_diff.passed
                    ]
                except Exception as e:
                    logger.warning(
                        f"Failed to resolve batch entities with Port, falling back to upserting all entities: {str(e)}"
                    )
                    modified_objects = await self.entities_state_applier.upsert(
                        objects_diff[0].entity_selector_diff.passed, user_agent_type
                    )
            else:
                modified_objects = await self.entities_state_applier.upsert(
                    objects_diff[0].entity_selector_diff.passed, user_agent_type
                )

            logger.info(
                "Load phase complete",
                batch_index=batch_index,
                entities_upserted=len(modified_objects),
            )

        return CalculationResult(
            number_of_transformed_entities=len(
                objects_diff[0].entity_selector_diff.passed
            ),
            entity_selector_diff=objects_diff[0].entity_selector_diff._replace(
                passed=modified_objects
            ),
            errors=objects_diff[0].errors,
            misconfigured_entity_keys=objects_diff[0].misconfigured_entity_keys,
        )

    async def _unregister_resource_raw(
        self,
        resource: ResourceConfig,
        results: list[RAW_ITEM],
        user_agent_type: UserAgentType,
    ) -> tuple[list[Entity], list[Exception]]:
        if resource.port.entity.mappings.is_using_search_identifier:
            logger.info(
                f"Skip unregistering resource of kind {resource.kind}, as mapping defined with search identifier"
            )
            return [], []

        objects_diff = await self._calculate_raw([(resource, results)])
        entities_selector_diff, errors, _, _ = objects_diff[0]

        await self.entities_state_applier.delete(
            entities_selector_diff.passed, user_agent_type
        )
        logger.info("Finished unregistering change")
        return entities_selector_diff.passed, errors

    @TimeMetric(MetricPhase.RESYNC)
    async def _register_in_batches(
        self,
        resource_config: ResourceConfig,
        user_agent_type: UserAgentType,
        index: int,
        dsp_enabled: bool = False,
        grouped: bool = False,
    ) -> tuple[list[Entity], list[Exception]]:
        # The DSP maps an entry that carries a resource id through every block of that
        # resource, so only a fetch made for the whole resource may carry it.
        entry_resource_id = resource_config.resource_id if grouped else None
        send_raw_data_examples_amount = (
            SEND_RAW_DATA_EXAMPLES_AMOUNT if ocean.config.send_raw_data_examples else 0
        )

        with logger.contextualize(etl_phase=ETLPhase.EXTRACT):
            logger.info("Starting extract phase")
            results, errors = await self._get_resource_raw_results(
                resource_config, send_raw_data_examples_amount
            )
            async_generators: list[ASYNC_GENERATOR_RESYNC_TYPE] = []
            raw_results: RAW_RESULT = []
            lakehouse_data_enabled = await is_lakehouse_data_enabled()

            for result in results:
                if isinstance(result, dict):
                    raw_results.append(result)
                else:
                    async_generators.append(result)

            buffer: LakehouseBuffer | None = (
                LakehouseBuffer(
                    sync_id=event.id,
                    kind=resource_config.kind,
                    resync_start_time=event.attributes.get("resync_start_time"),
                    event_type=LakehouseEventType.RESYNC,
                    flush_interval_seconds=ocean.config.lakehouse_buffer_interval_seconds,
                    max_buffer_count=ocean.config.lakehouse_buffer_max_count,
                    fatal=dsp_enabled,
                )
                if lakehouse_data_enabled
                else None
            )

            logger.info(
                "Extract phase complete",
                raw_items=len(raw_results),
                async_generators=len(async_generators),
            )

        passed_entities = []
        number_of_raw_results = 0
        number_of_transformed_entities = 0
        batch_index = 0

        if raw_results:
            if lakehouse_data_enabled and buffer:
                metadata = LakehouseDataEntryMetadata(
                    operation=LakehouseOperation.UPSERT,
                    resource_index=index,
                    extraction_timestamp=int(datetime.now().timestamp() * 1000),
                    selector_hash=selector_hash_from_resource(resource_config),
                )
                if entry_resource_id:
                    metadata["resource_id"] = entry_resource_id
                lakehouse_data_entry = build_lakehouse_data_entry(
                    items=raw_results,
                    metadata=metadata,
                    export_env_variables=resource_config.selector.export_env_variables,
                )
                await buffer.add(lakehouse_data_entry)
            batch_index += 1
            number_of_raw_results += len(raw_results)

            if not await is_dsp_mode_enabled():
                calculation_result = await self._register_resource_raw(
                    resource_config,
                    raw_results,
                    user_agent_type,
                    batch_index=batch_index,
                )
                errors.extend(calculation_result.errors)
                passed_entities = list(calculation_result.entity_selector_diff.passed)
                number_of_transformed_entities += (
                    calculation_result.number_of_transformed_entities
                )
                logger.info(
                    f"Finished registering change for {len(raw_results)} raw results for kind: {resource_config.kind}. {len(passed_entities)} entities were affected"
                )

        for generator in async_generators:
            try:
                async for items in generator:
                    batch_index += 1
                    if lakehouse_data_enabled and buffer:
                        metadata = LakehouseDataEntryMetadata(
                            operation=LakehouseOperation.UPSERT,
                            resource_index=index,
                            extraction_timestamp=int(datetime.now().timestamp() * 1000),
                            selector_hash=selector_hash_from_resource(resource_config),
                        )
                        if entry_resource_id:
                            metadata["resource_id"] = entry_resource_id
                        lakehouse_data_entry = build_lakehouse_data_entry(
                            items=items,
                            metadata=metadata,
                            export_env_variables=resource_config.selector.export_env_variables,
                        )
                        await buffer.add(lakehouse_data_entry)
                    number_of_raw_results += len(items)

                    if not await is_dsp_mode_enabled():
                        calculation_result = await self._register_resource_raw(
                            resource_config,
                            items,
                            user_agent_type,
                            batch_index=batch_index,
                        )
                        passed_entities.extend(
                            calculation_result.entity_selector_diff.passed
                        )
                        errors.extend(calculation_result.errors)
                        number_of_transformed_entities += (
                            calculation_result.number_of_transformed_entities
                        )
            except* OceanAbortException as error:
                ocean.metrics.sync_state = SyncState.FAILED
                errors.append(error)

        if buffer:
            await buffer.flush()

        logger.info(
            f"Finished registering kind: {resource_config.kind}-{resource.resource.index} ,{len(passed_entities)} entities out of {number_of_raw_results} raw results"
        )

        ocean.metrics.set_metric(
            name=MetricType.SUCCESS_NAME,
            labels=[ocean.metrics.current_resource_kind(), MetricPhase.RESYNC],
            value=int(not errors),
        )

        ocean.metrics.inc_metric(
            name=MetricType.OBJECT_COUNT_NAME,
            labels=[
                ocean.metrics.current_resource_kind(),
                MetricPhase.EXTRACT,
                MetricPhase.ExtractResult.EXTRACTED,
            ],
            value=number_of_raw_results,
        )

        ocean.metrics.inc_metric(
            name=MetricType.OBJECT_COUNT_NAME,
            labels=[
                ocean.metrics.current_resource_kind(),
                MetricPhase.TRANSFORM,
                MetricPhase.TransformResult.TRANSFORMED,
            ],
            value=number_of_transformed_entities,
        )
        if number_of_raw_results > number_of_transformed_entities:
            ocean.metrics.inc_metric(
                name=MetricType.OBJECT_COUNT_NAME,
                labels=[
                    ocean.metrics.current_resource_kind(),
                    MetricPhase.TRANSFORM,
                    MetricPhase.TransformResult.FILTERED_OUT,
                ],
                value=number_of_raw_results - number_of_transformed_entities,
            )

        return passed_entities, errors

    async def register_raw(
        self,
        kind: str,
        results: list[dict[Any, Any]],
        user_agent_type: UserAgentType,
    ) -> list[Entity]:
        """Register raw entities of a specific kind.

        This method registers raw entities of a specific kind into Port.
        When lakehouse is enabled, raw items are posted first. In DSP mode with
        lakehouse enabled, Ocean-core transform/load is skipped (DSP processes
        via lakehouse), matching live events.

        Args:
            kind (str): The kind of raw entities being registered.
            results (list[dict[Any, Any]]): The raw entity results to be registered.
            user_agent_type (UserAgentType): The type of user agent.

        Returns:
            list[Entity]: A list of registered entities. Empty when DSP mode
            handles processing via lakehouse.
        """
        logger.info(f"Registering state for {kind}")
        config = await self.port_app_config_handler.get_port_app_config()
        resource_mappings = raw_kind_resource_mappings(config.resources, kind)

        if not resource_mappings:
            return []

        if await post_raw_to_lakehouse_and_should_skip_ocean_core(
            kind,
            results,
            LakehouseOperation.UPSERT,
            resource_mappings,
        ):
            return []

        mappings_only = [resource for _, resource in resource_mappings]
        diffs, errors, _, misconfigured_entity_keys = zip(
            *await asyncio.gather(
                *(
                    self._register_resource_raw(
                        resource, results, user_agent_type, True
                    )
                    for resource in mappings_only
                )
            )
        )

        diffs = list(diffs)
        errors = sum(errors, [])
        misconfigured_entity_keys = list(misconfigured_entity_keys)

        if errors:
            message = f"Failed to register {len(errors)} entities. Skipping delete phase due to incomplete state"
            logger.error(message, exc_info=errors)
            raise ExceptionGroup(
                message,
                errors,
            )

        registered_entities, entities_to_delete = zip_and_sum(diffs)

        registered_entities_attributes = {
            (entity.identifier, entity.blueprint) for entity in registered_entities
        }

        filtered_entities_to_delete: list[
            Entity
        ] = await ocean.port_client.search_batch_entities(
            user_agent_type,
            [
                entity
                for entity in entities_to_delete
                if not entity.is_using_search_identifier
                and (entity.identifier, entity.blueprint)
                not in registered_entities_attributes
            ],
        )

        if filtered_entities_to_delete:
            logger.info(
                f"Deleting {len(filtered_entities_to_delete)} entities that didn't pass any of the selectors"
            )

            await self.entities_state_applier.delete(
                filtered_entities_to_delete, user_agent_type
            )

        return registered_entities

    async def unregister_raw(
        self,
        kind: str,
        results: list[dict[Any, Any]],
        user_agent_type: UserAgentType,
    ) -> list[Entity]:
        """Unregister raw entities of a specific kind.

        This method unregisters raw entities of a specific kind from Port.
        When lakehouse is enabled, raw items are posted as DELETE first. In DSP
        mode with lakehouse enabled, Ocean-core delete is skipped (DSP processes
        via lakehouse), matching live events.

        Args:
            kind (str): The kind of raw entities being unregistered.
            results (list[dict[Any, Any]]): The raw entity results to be unregistered.
            user_agent_type (UserAgentType): The type of user agent.

        Returns:
            list[Entity]: A list of unregistered entities. Empty when DSP mode
            handles processing via lakehouse.
        """
        logger.info(f"Unregistering state for {kind}")
        config = await self.port_app_config_handler.get_port_app_config()
        resource_mappings = raw_kind_resource_mappings(config.resources, kind)

        if not resource_mappings:
            return []

        if await post_raw_to_lakehouse_and_should_skip_ocean_core(
            kind,
            results,
            LakehouseOperation.DELETE,
            resource_mappings,
        ):
            return []

        mappings_only = [resource for _, resource in resource_mappings]
        entities, errors = zip_and_sum(
            await asyncio.gather(
                *(
                    self._unregister_resource_raw(resource, results, user_agent_type)
                    for resource in mappings_only
                )
            )
        )

        if errors:
            message = f"Failed to unregister all entities with {len(errors)} errors"
            logger.error(message, exc_info=errors)
            raise ExceptionGroup(
                message,
                errors,
            )

        return entities

    async def update_raw_diff(
        self,
        kind: str,
        raw_desired_state: RawEntityDiff,
        user_agent_type: UserAgentType,
    ) -> None:
        """Update the difference in state for raw entities of a specific kind.

        This method updates the difference in state for raw entities of a specific kind.

        Args:
            kind (str): The kind of raw entities being updated.
            raw_desired_state (RawEntityDiff): The desired state difference of raw entities.
            user_agent_type (UserAgentType): The type of user agent.
        """
        logger.info(f"Updating state for {kind}")
        config = await self.port_app_config_handler.get_port_app_config()
        resource_mappings = [
            resource for resource in config.resources if resource.kind == kind
        ]

        with logger.contextualize(kind=kind):
            logger.info(f"Found {len(resource_mappings)} resources for {kind}")

            entities_before, _ = zip(
                await self._calculate_raw(
                    [
                        (mapping, raw_desired_state["before"])
                        for mapping in resource_mappings
                    ]
                )
            )

            entities_after, after_errors = await self._calculate_raw(
                [(mapping, raw_desired_state["after"]) for mapping in resource_mappings]
            )

            entities_before_flatten: list[Entity] = sum(
                (entities_diff.passed for entities_diff in entities_before), []
            )

            entities_after_flatten: list[Entity] = sum(
                (entities_diff.passed for entities_diff in entities_after), []
            )

            if after_errors:
                message = (
                    f"Failed to calculate diff for entities with {len(after_errors)} errors. "
                    f"Skipping delete phase due to incomplete state"
                )
                logger.error(message, exc_info=after_errors)
                entities_before_flatten = []

            await self.entities_state_applier.apply_diff(
                {"before": entities_before_flatten, "after": entities_after_flatten},
                user_agent_type,
            )

    async def sort_and_upsert_failed_entities(
        self, user_agent_type: UserAgentType
    ) -> None:
        try:
            if not event.entity_topological_sorter.should_execute():
                return None
            logger.info(
                f"Executings topological sort of {event.entity_topological_sorter.get_entities_count()} entities failed to upsert.",
                failed_toupsert_entities_count=event.entity_topological_sorter.get_entities_count(),
            )

            for entity in event.entity_topological_sorter.get_entities():
                await self.entities_state_applier.context.port_client.upsert_entity(
                    entity,
                    event.port_app_config.get_port_request_options(),
                    user_agent_type,
                    should_raise=False,
                )

        except OceanAbortException as ocean_abort:
            logger.info(
                f"Failed topological sort of failed to upsert entities - trying to upsert unordered {event.entity_topological_sorter.get_entities_count()} entities.",
                failed_topological_sort_entities_count=event.entity_topological_sorter.get_entities_count(),
            )
            if isinstance(ocean_abort.__cause__, CycleError):
                for entity in event.entity_topological_sorter.get_entities(False):
                    await self.entities_state_applier.context.port_client.upsert_entity(
                        entity,
                        event.port_app_config.get_port_request_options(),
                        user_agent_type,
                        should_raise=False,
                    )

    async def _process_resource(
        self,
        resource: ResourceConfig,
        index: int,
        user_agent_type: UserAgentType,
        grouped: bool = False,
    ) -> tuple[list[Entity], list[Exception]]:
        # create resource context per resource kind, so resync method could have access to the resource
        # config as we might have multiple resources in the same event
        async with resource_context(resource, index):
            is_incremental = event.event_type == EventType.INCREMENTAL_RESYNC
            await start_monitoring()
            resource_kind_id = f"{resource.kind}-{index}"
            ocean.metrics.sync_state = SyncState.SYNCING

            # Start monitoring resource usage for this kind
            start_kind_tracking(resource_kind_id)

            dsp_enabled = await is_dsp_mode_enabled()

            if not is_incremental:
                await ocean.metrics.report_kind_sync_metrics(
                    kind=resource_kind_id,
                    blueprint=resource.port.entity.mappings.blueprint,
                    dsp_enabled=dsp_enabled,
                )

            resync_id = ocean.metrics.event_id
            if dsp_enabled and resync_id:
                await ocean.app.lifecycle_client.notify_started(
                    event_id=resync_id,
                    integration_id=ocean.config.integration.identifier,
                    integration_type=ocean.config.integration.type,
                    granularity=GranularityType.KIND,
                    kind_identifier=resource_kind_id,
                )

            task = asyncio.create_task(
                self._register_in_batches(
                    resource, user_agent_type, index, dsp_enabled, grouped
                )
            )
            event.on_abort(lambda: task.cancel())

            kind_results: tuple[list[Entity], list[Exception]] = ([], [])
            try:
                kind_results = await task
                if ocean.metrics.sync_state != SyncState.FAILED:
                    ocean.metrics.sync_state = SyncState.COMPLETED
            except asyncio.CancelledError:
                if event.external_abort:
                    raise
                logger.warning(f"Resource {resource.kind} processing was aborted")
                ocean.metrics.sync_state = SyncState.ABORTED
                if dsp_enabled and resync_id:
                    await ocean.app.lifecycle_client.notify_aborted(
                        event_id=resync_id,
                        granularity=GranularityType.KIND,
                        kind_identifier=resource_kind_id,
                    )
                raise
            except Exception as e:
                logger.error(
                    f"Resource {resource.kind} processing failed unexpectedly: {e}"
                )
                ocean.metrics.sync_state = SyncState.FAILED
                kind_results = ([], [e])
            finally:
                # Stop tracking and report resource usage metrics
                stop_kind_tracking(resource_kind_id)
                await stop_monitoring()

            if not is_incremental:
                await ocean.metrics.send_metrics_to_webhook(kind=resource_kind_id)
                await ocean.metrics.report_kind_sync_metrics(
                    kind=resource_kind_id,
                    blueprint=resource.port.entity.mappings.blueprint,
                    dsp_enabled=dsp_enabled,
                )

            if dsp_enabled and resync_id:
                if ocean.metrics.sync_state == SyncState.FAILED:
                    _log_kind_fetch_failure(resource_kind_id, kind_results[1])
                    await ocean.app.lifecycle_client.notify_failed(
                        event_id=resync_id,
                        granularity=GranularityType.KIND,
                        kind_identifier=resource_kind_id,
                    )
                else:
                    await ocean.app.lifecycle_client.notify_finished(
                        event_id=resync_id,
                        integration_type=ocean.config.integration.type,
                        granularity=GranularityType.KIND,
                        kind_identifier=resource_kind_id,
                    )

            return kind_results

    async def process_resource(
        self,
        resource: ResourceConfig,
        index: int,
        user_agent_type: UserAgentType,
        grouped: bool = False,
    ) -> tuple[list[Entity], list[Exception]]:
        with logger.contextualize(resource_kind=resource.kind, index=index):
            return await self._process_resource(
                resource, index, user_agent_type, grouped
            )

    @TimeMetricWithResourceKind(MetricPhase.RESYNC)
    async def _resync_reconciliation(
        self,
        creation_results: list[tuple[list[Entity], list[Exception]]],
        did_fetched_current_state: bool,
        user_agent_type: UserAgentType,
        app_config: Any,
        silent: bool = True,
    ) -> bool:
        """Handle the reconciliation phase of the resync process.

        This method handles:
        1. Sorting and upserting failed entities
        2. Checking if current state was fetched
        3. Calculating resync diff
        4. Handling errors
        5. Deleting entities that are no longer needed
        6. Executing resync complete hooks

        Args:
            creation_results (list[tuple[list[Entity], list[Exception]]]): Results from entity creation
            did_fetched_current_state (bool): Whether the current state was successfully fetched
            user_agent_type (UserAgentType): The type of user agent
            app_config (Any): The application configuration
            silent (bool): Whether to raise exceptions or handle them silently

        """
        with logger.contextualize(etl_phase=ETLPhase.RECONCILIATION):
            logger.info("Starting reconciliation phase")

            await self.sort_and_upsert_failed_entities(user_agent_type)

            if not did_fetched_current_state:
                logger.warning(
                    "Due to an error before the resync, the previous state of entities at Port is unknown."
                    " Skipping delete phase due to unknown initial state."
                )
                return False

            logger.info("Starting resync diff calculation")
            generated_entities, errors = zip_and_sum(creation_results) or [
                [],
                [],
            ]

            if errors:
                message = f"Resync failed with {len(errors)} errors, skipping delete phase due to incomplete state"
                error_group = ExceptionGroup(
                    message,
                    errors,
                )
                if not silent:
                    raise error_group

                logger.error(message, exc_info=error_group)
                return False

            logger.info(
                f"Running resync diff calculation, number of entities created during sync: {len(generated_entities)}"
            )
            resync_start_time: datetime | None = event.attributes.get(
                "resync_start_time"
            )
            if not (resync_start_time and isinstance(resync_start_time, datetime)):
                logger.warning(
                    "Resync start time is not set, fetching all entities from Port with no updatedAt filter"
                )
                before: str | None = None
            else:
                before = resync_start_time.isoformat()
            logger.info(
                "Fetching current entity state from Port",
                entities_synced=len(generated_entities),
            )
            entities_at_port = await ocean.port_client.search_entities(
                user_agent_type, before=before
            )
            entities_to_delete = max(0, len(entities_at_port) - len(generated_entities))
            logger.info(
                "Calculating diff and deleting stale entities",
                entities_at_port=len(entities_at_port),
                entities_synced=len(generated_entities),
                entities_to_delete=entities_to_delete,
            )

            await self.entities_state_applier.delete_diff(
                {"before": entities_at_port, "after": generated_entities},
                user_agent_type,
                app_config.entity_deletion_threshold,
            )

            logger.info(
                "Reconciliation phase complete",
                entities_at_port=len(entities_at_port),
                entities_synced=len(generated_entities),
                entities_to_delete=entities_to_delete,
            )

            logger.info("Resync finished successfully")

            # Execute resync_complete hooks
            logger.info("Executing resync_complete hooks")

            for resync_complete_fn in self.event_strategy.resync_complete:
                await resync_complete_fn()

            logger.info("Finished executing resync_complete hooks")

            return True

    async def resync_reconciliation(
        self,
        creation_results: list[tuple[list[Entity], list[Exception]]],
        did_fetched_current_state: bool,
        user_agent_type: UserAgentType,
        app_config: Any,
        silent: bool = True,
    ) -> bool:
        return await self._resync_reconciliation(
            creation_results,
            did_fetched_current_state,
            user_agent_type,
            app_config,
            silent,
        )

    async def _handle_resync_abortion(
        self,
        creation_results: list[tuple[list[Entity], list[Exception]]],
        fetch_units: list[FetchUnit],
        dsp_enabled: bool = False,
    ) -> None:
        """Handle resync abortion by updating metrics for runtime, pending resources, and reconciliation.

        Args:
            creation_results: Results of the fetch units processed so far
            fetch_units: The resync's fetch units, in processing order
        """
        async with metric_resource_context(MetricResourceKind.RUNTIME):
            ocean.metrics.sync_state = SyncState.ABORTED
            await ocean.metrics.send_metrics_to_webhook(kind=MetricResourceKind.RUNTIME)
            await ocean.metrics.report_sync_metrics(
                kinds=[MetricResourceKind.RUNTIME], dsp_enabled=dsp_enabled
            )

        for pending_unit in fetch_units[len(creation_results) :]:
            pending_resource = pending_unit.resource
            pending_kind_id = pending_unit.kind_identifier
            async with metric_resource_context(pending_kind_id):
                ocean.metrics.sync_state = SyncState.ABORTED
                await ocean.metrics.send_metrics_to_webhook(kind=pending_kind_id)
                await ocean.metrics.report_kind_sync_metrics(
                    kind=pending_kind_id,
                    blueprint=pending_resource.port.entity.mappings.blueprint,
                    dsp_enabled=dsp_enabled,
                )

        async with metric_resource_context(MetricResourceKind.RECONCILIATION):
            ocean.metrics.sync_state = SyncState.ABORTED
            ocean.metrics.set_metric(
                name=MetricType.SUCCESS_NAME,
                labels=[MetricResourceKind.RECONCILIATION, MetricPhase.RESYNC],
                value=0,
            )
            await ocean.metrics.send_metrics_to_webhook(
                kind=MetricResourceKind.RECONCILIATION
            )
            await ocean.metrics.report_sync_metrics(
                kinds=[MetricResourceKind.RECONCILIATION], dsp_enabled=dsp_enabled
            )

    async def _poll_for_lifecycle_abort(self, resync_id: str) -> None:
        while not event.aborted:
            await asyncio.sleep(LIFECYCLE_ABORT_POLL_INTERVAL_SECONDS)
            status = await ocean.app.lifecycle_client.get_resync_status(resync_id)
            if status != "aborted":
                continue
            logger.warning(
                "Lifecycle API reported aborted status; cancelling Ocean resync",
                resync_id=resync_id,
            )
            event.abort(external_abort=True)
            return

    async def _sync_incremental_kind(
        self,
        resource: ResourceConfig,
        index: int,
        cursor: datetime,
        next_cursor: datetime,
        cursor_store: CursorStore,
        user_agent_type: UserAgentType,
        integration_type: str,
        integration_id: str,
        kind_identifier: str,
        grouped: bool = False,
    ) -> bool:
        """Sync one kind incrementally. Returns True when the cursor was advanced."""
        kind_started_at = time.monotonic()
        try:
            with with_active_incremental_cursor(cursor):
                entities, errors = await self.process_resource(
                    resource, index, user_agent_type, grouped=grouped
                )

            if errors:
                ocean.metrics.set_metric(
                    name=MetricType.INCREMENTAL_KIND_DURATION_NAME,
                    labels=[integration_type, kind_identifier],
                    value=time.monotonic() - kind_started_at,
                )
                ocean.metrics.inc_metric(
                    name=MetricType.INCREMENTAL_RUN_ERRORS_TOTAL_NAME,
                    labels=[integration_type, "kind_errors"],
                    value=1,
                )
                logger.error(
                    "Incremental sync failed — cursor not updated, next run will retry",
                    integration_type=integration_type,
                    integration_id=integration_id,
                    event_id=event.id,
                    kind=resource.kind,
                    index=index,
                    error="; ".join(str(error) for error in errors),
                )
                return False

            await cursor_store.save(resource.kind, index, next_cursor)
            ocean.metrics.set_metric(
                name=MetricType.INCREMENTAL_KIND_DURATION_NAME,
                labels=[integration_type, kind_identifier],
                value=time.monotonic() - kind_started_at,
            )
            logger.info(
                "Incremental sync kind completed",
                integration_type=integration_type,
                integration_id=integration_id,
                event_id=event.id,
                kind=resource.kind,
                index=index,
                items_fetched=len(entities),
            )
            return True
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            ocean.metrics.set_metric(
                name=MetricType.INCREMENTAL_KIND_DURATION_NAME,
                labels=[integration_type, kind_identifier],
                value=time.monotonic() - kind_started_at,
            )
            ocean.metrics.inc_metric(
                name=MetricType.INCREMENTAL_RUN_ERRORS_TOTAL_NAME,
                labels=[integration_type, "kind_exception"],
                value=1,
            )
            logger.error(
                "Incremental sync failed — cursor not updated, next run will retry",
                integration_type=integration_type,
                integration_id=integration_id,
                event_id=event.id,
                kind=resource.kind,
                index=index,
                error=str(exc),
            )
            return False

    async def sync_incremental(
        self,
        interval_seconds: int,
        trigger_type: TriggerType = "machine",
        user_agent_type: UserAgentType = UserAgentType.exporter,
    ) -> None:
        """Run incremental sync for all kinds registered with ``on_incremental_resync``.

        Cursor semantics
        ----------------
        * ``next_cursor`` is snapshotted at the start of the run so items that
          change during the fetch window are picked up on the next run.
        * On failure the cursor is not advanced, allowing the next run to retry
          from the same starting point.
        * When no cursor exists (first run) the seed is ``now − interval_seconds``.
        """
        integration_type = ocean.config.integration.type
        integration_id = ocean.config.integration.identifier

        async with event_context(
            EventType.INCREMENTAL_RESYNC, trigger_type=trigger_type
        ):
            ocean.metrics.event_id = event.id
            logger.info(
                "Incremental resync triggered",
                integration_type=integration_type,
                integration_id=integration_id,
                event_id=event.id,
                interval_seconds=interval_seconds,
            )
            dsp_enabled = await is_dsp_mode_enabled()
            run_started_at_monotonic = time.monotonic()
            kinds_succeeded = 0
            kind_identifier: str | None = None
            kinds_total = 0
            try:
                app_config = await self.port_app_config_handler.get_port_app_config(
                    use_cache=False
                )

                # A grouped resource syncs under its head block, with the head's cursor.
                exported = {
                    index
                    for index, _resource in resources_for_resync(
                        app_config.resources, system_blueprint=False
                    )
                }
                incremental_units = [
                    unit
                    for unit in group_resources_for_fetch(
                        app_config.resources, dsp_enabled
                    )
                    if unit.index in exported
                    and self.event_strategy.incremental.get(unit.resource.kind)
                ]

                if not incremental_units:
                    logger.info(
                        "No kinds registered for incremental sync, skipping",
                        integration_type=integration_type,
                        integration_id=integration_id,
                        event_id=event.id,
                    )
                    return

                logger.info(
                    "Incremental sync kinds registered",
                    integration_type=integration_type,
                    integration_id=integration_id,
                    event_id=event.id,
                    kinds=[unit.resource.kind for unit in incremental_units],
                )

                cursor_store = CursorStore(ocean.port_client)
                run_started_at = datetime.now(timezone.utc)
                kinds_total = len(incremental_units)

                if dsp_enabled:
                    await ocean.app.lifecycle_client.notify_resync_started(
                        resync_id=event.id,
                        integration_id=ocean.config.integration.identifier,
                        integration_type=ocean.config.integration.type,
                        started_at=datetime.now(timezone.utc),
                        mapping=app_config.to_dsp_lifecycle_mapping(),
                        sync_type=SyncType.INCREMENTAL_RESYNC.value,
                        kind_identifiers=[
                            unit.kind_identifier for unit in incremental_units
                        ],
                    )

                for unit in incremental_units:
                    index, resource_cfg = unit.index, unit.resource
                    stored_cursor = await cursor_store.get(resource_cfg.kind, index)
                    effective_cursor = stored_cursor or (
                        run_started_at - timedelta(seconds=interval_seconds)
                    )
                    cursor_age_seconds = (
                        run_started_at - effective_cursor
                    ).total_seconds()
                    kind_identifier = unit.kind_identifier

                    ocean.metrics.set_metric(
                        name=MetricType.INCREMENTAL_CURSOR_AGE_NAME,
                        labels=[integration_type, kind_identifier],
                        value=cursor_age_seconds,
                    )

                    logger.info(
                        "Starting incremental sync for kind",
                        integration_type=integration_type,
                        integration_id=integration_id,
                        event_id=event.id,
                        kind=resource_cfg.kind,
                        index=index,
                        cursor=effective_cursor.isoformat(),
                        next_cursor=run_started_at.isoformat(),
                    )

                    if not await self._sync_incremental_kind(
                        resource_cfg,
                        index,
                        effective_cursor,
                        run_started_at,
                        cursor_store,
                        user_agent_type,
                        integration_type,
                        integration_id,
                        kind_identifier,
                        unit.grouped,
                    ):
                        logger.error(
                            "Incremental sync run failed",
                            integration_type=integration_type,
                            integration_id=integration_id,
                            event_id=event.id,
                            interval_seconds=interval_seconds,
                            kinds_total=kinds_total,
                            kinds_succeeded=kinds_succeeded,
                            success=False,
                        )
                        if dsp_enabled:
                            await ocean.app.lifecycle_client.notify_resync_failed(
                                resync_id=event.id,
                                integration_id=ocean.config.integration.identifier,
                                integration_type=ocean.config.integration.type,
                            )
                        return
                    kinds_succeeded += 1

                if dsp_enabled:
                    await ocean.app.lifecycle_client.notify_resync_finished(
                        resync_id=event.id,
                        integration_id=ocean.config.integration.identifier,
                        integration_type=ocean.config.integration.type,
                    )

                logger.info(
                    "Incremental sync completed",
                    integration_type=integration_type,
                    integration_id=integration_id,
                    event_id=event.id,
                    interval_seconds=interval_seconds,
                    kinds_total=kinds_total,
                    kinds_succeeded=kinds_succeeded,
                    duration_seconds=round(
                        time.monotonic() - run_started_at_monotonic, 3
                    ),
                    success=True,
                )
            except asyncio.CancelledError:
                ocean.metrics.inc_metric(
                    name=MetricType.INCREMENTAL_RUN_INTERRUPTED_TOTAL_NAME,
                    labels=[integration_type, "cancelled"],
                    value=1,
                )
                logger.warning(
                    "Incremental sync was aborted",
                    integration_type=integration_type,
                    integration_id=integration_id,
                    event_id=event.id,
                    interval_seconds=interval_seconds,
                    kinds_total=kinds_total,
                    kinds_succeeded=kinds_succeeded,
                    during_kind=kind_identifier,
                )
                if dsp_enabled:
                    await ocean.app.lifecycle_client.notify_resync_aborted(
                        resync_id=event.id,
                        integration_id=ocean.config.integration.identifier,
                        integration_type=ocean.config.integration.type,
                    )
                raise
            except Exception as e:
                ocean.metrics.inc_metric(
                    name=MetricType.INCREMENTAL_RUN_ERRORS_TOTAL_NAME,
                    labels=[integration_type, "unexpected"],
                    value=1,
                )
                logger.error(
                    "Incremental sync failed unexpectedly",
                    integration_type=integration_type,
                    integration_id=integration_id,
                    event_id=event.id,
                    error=str(e),
                )
                if dsp_enabled:
                    await ocean.app.lifecycle_client.notify_resync_failed(
                        resync_id=event.id,
                        integration_id=ocean.config.integration.identifier,
                        integration_type=ocean.config.integration.type,
                    )
                raise
            finally:
                ocean.metrics.clear_sync_context()

    @TimeMetric(MetricPhase.RESYNC)
    async def sync_raw_all(
        self,
        _: dict[Any, Any] | None = None,
        trigger_type: TriggerType = "machine",
        user_agent_type: UserAgentType = UserAgentType.exporter,
        silent: bool = True,
    ) -> bool:
        """Perform a full synchronization of raw entities.

        This method performs a full synchronization of raw entities, including registration, unregistration,
        and state updates.

        Args:
            _ (dict[Any, Any] | None): Resync arguments. systemBlueprint resources
                are exported only when this contains systemBlueprint true.
            trigger_type (TriggerType): The type of trigger for the synchronization.
            user_agent_type (UserAgentType): The type of user agent.
            silent (bool): Whether to raise exceptions or handle them silently.
        """
        logger.info("Resync was triggered")

        async with event_context(
            EventType.RESYNC,
            trigger_type=trigger_type,
            attributes={"resync_start_time": datetime.now(timezone.utc)},
        ):
            ocean.metrics.event_id = event.id

            # If a resync is triggered due to a mappings change, we want to make sure that we have the updated version
            # rather than the old cache
            app_config = await self.port_app_config_handler.get_port_app_config(
                use_cache=False
            )
            dsp_enabled = await is_dsp_mode_enabled()
            if not app_config.resources:
                logger.info(
                    "Port app config has no resources configured; "
                    "skipping resync as no-op until mapping is configured"
                )
                if dsp_enabled:
                    await ocean.app.lifecycle_client.notify_resync_started(
                        resync_id=event.id,
                        integration_id=ocean.config.integration.identifier,
                        integration_type=ocean.config.integration.type,
                        started_at=datetime.now(timezone.utc),
                        mapping=app_config.to_dsp_lifecycle_mapping(),
                        sync_type=SyncType.FULL_SYNC.value,
                    )
                ocean.metrics.initialize_metrics([MetricResourceKind.RUNTIME])
                async with metric_resource_context(MetricResourceKind.RUNTIME):
                    ocean.metrics.sync_state = SyncState.COMPLETED
                    ocean.metrics.set_metric(
                        name=MetricType.SUCCESS_NAME,
                        labels=[MetricResourceKind.RUNTIME, MetricPhase.RESYNC],
                        value=1,
                    )
                    await ocean.metrics.send_metrics_to_webhook(
                        kind=MetricResourceKind.RUNTIME
                    )
                    await ocean.metrics.report_sync_metrics(
                        kinds=[MetricResourceKind.RUNTIME],
                        dsp_enabled=dsp_enabled,
                    )
                if dsp_enabled:
                    await ocean.app.lifecycle_client.notify_resync_finished(
                        resync_id=event.id,
                        integration_id=ocean.config.integration.identifier,
                        integration_type=ocean.config.integration.type,
                    )
                return True

            logger.info(
                f"Resync will use the following mappings: {json.loads(app_config.json())}"
            )

            lifecycle_poll_task: asyncio.Task[None] | None = None
            if dsp_enabled:
                logger.bind(local_only=True).info(
                    "DSP mode active: ocean-core will skip transform, load and reconciliation"
                )

            # In DSP mode a grouped resource is fetched once, under its head block's slot.
            export_system_blueprints = system_blueprint_requested(_)
            exported = {
                index
                for index, _resource in resources_for_resync(
                    app_config.resources, export_system_blueprints
                )
            }
            fetch_units = [
                unit
                for unit in group_resources_for_fetch(app_config.resources, dsp_enabled)
                if unit.index in exported
            ]
            if not fetch_units:
                logger.info(
                    "Resync skipped: every configured resource is a system blueprint"
                )
                return True
            kinds = [unit.kind_identifier for unit in fetch_units]
            blueprints = [
                unit.resource.port.entity.mappings.blueprint for unit in fetch_units
            ]
            ocean.metrics.initialize_metrics(kinds)
            await ocean.metrics.report_sync_metrics(
                kinds=kinds, blueprints=blueprints, dsp_enabled=dsp_enabled
            )

            async with metric_resource_context(MetricResourceKind.RUNTIME):
                ocean.metrics.sync_state = SyncState.SYNCING
                ocean.metrics.set_metric(
                    name=MetricType.SUCCESS_NAME,
                    labels=[MetricResourceKind.RUNTIME, MetricPhase.RESYNC],
                    value=0,
                )

                await ocean.metrics.send_metrics_to_webhook(
                    kind=MetricResourceKind.RUNTIME
                )
                await ocean.metrics.report_sync_metrics(
                    kinds=[MetricResourceKind.RUNTIME], dsp_enabled=dsp_enabled
                )

            # Clear cache
            await ocean.app.cache_provider.clear()
            ocean.port_client.clear_blueprint_cache()

            if dsp_enabled:
                await ocean.app.lifecycle_client.notify_resync_started(
                    resync_id=event.id,
                    integration_id=ocean.config.integration.identifier,
                    integration_type=ocean.config.integration.type,
                    started_at=datetime.now(timezone.utc),
                    mapping=app_config.to_dsp_lifecycle_mapping(),
                    sync_type=SyncType.FULL_SYNC.value,
                    kind_identifiers=(
                        kinds if len(exported) != len(app_config.resources) else None
                    ),
                )
                lifecycle_poll_task = asyncio.create_task(
                    self._poll_for_lifecycle_abort(event.id)
                )

            try:
                # Execute resync_start hooks
                for resync_start_fn in self.event_strategy.resync_start:
                    await resync_start_fn()

                did_fetched_current_state = True
            except httpx.HTTPError as e:
                logger.warning(
                    "Failed to fetch the current state of entities at Port. "
                    "Skipping delete phase due to unknown initial state. "
                    f"Error: {e}\n"
                    f"Response status code: {e.response.status_code if isinstance(e, httpx.HTTPStatusError) else None}\n"
                    f"Response content: {e.response.text if isinstance(e, httpx.HTTPStatusError) else None}\n"
                )
                did_fetched_current_state = False

            creation_results: list[tuple[list[Entity], list[Exception]]] = []

            try:
                for unit in fetch_units:
                    logger.bind(resource_kind=unit.resource.kind).info(
                        f"Starting processing resource {unit.resource.kind} with index {unit.index}"
                    )
                    creation_results.append(
                        await self.process_resource(
                            unit.resource,
                            unit.index,
                            user_agent_type,
                            grouped=unit.grouped,
                        )
                    )

            except asyncio.CancelledError:
                if event.external_abort:
                    return

                logger.warning(
                    "Resync aborted successfully, skipping delete phase. This leads to an incomplete state"
                )
                await self._handle_resync_abortion(
                    creation_results, fetch_units, dsp_enabled=dsp_enabled
                )
                if dsp_enabled:
                    await ocean.app.lifecycle_client.notify_resync_aborted(
                        resync_id=event.id,
                        integration_id=ocean.config.integration.identifier,
                        integration_type=ocean.config.integration.type,
                    )
                raise
            except Exception as e:
                logger.error(f"Error in resync: {e}")
                await self._handle_resync_abortion(
                    creation_results, fetch_units, dsp_enabled=dsp_enabled
                )
                if dsp_enabled:
                    await ocean.app.lifecycle_client.notify_resync_failed(
                        resync_id=event.id,
                        integration_id=ocean.config.integration.identifier,
                        integration_type=ocean.config.integration.type,
                    )
                raise
            else:
                async with metric_resource_context(MetricResourceKind.RECONCILIATION):
                    ocean.metrics.sync_state = SyncState.SYNCING
                    ocean.metrics.set_metric(
                        name=MetricType.SUCCESS_NAME,
                        labels=[MetricResourceKind.RECONCILIATION, MetricPhase.RESYNC],
                        value=0,
                    )
                    await ocean.metrics.send_metrics_to_webhook(
                        kind=MetricResourceKind.RECONCILIATION
                    )
                    await ocean.metrics.report_sync_metrics(
                        kinds=[MetricResourceKind.RECONCILIATION],
                        dsp_enabled=dsp_enabled,
                    )

                if dsp_enabled:
                    logger.bind(local_only=True).info(
                        "DSP mode active: skipping reconciliation, raw data handed off to external processor"
                    )
                    async with metric_resource_context(
                        MetricResourceKind.RECONCILIATION
                    ):
                        ocean.metrics.sync_state = SyncState.COMPLETED
                        ocean.metrics.set_metric(
                            name=MetricType.SUCCESS_NAME,
                            labels=[
                                MetricResourceKind.RECONCILIATION,
                                MetricPhase.RESYNC,
                            ],
                            value=1,
                        )
                        await ocean.metrics.send_metrics_to_webhook(
                            kind=MetricResourceKind.RECONCILIATION
                        )
                        await ocean.metrics.report_kind_sync_metrics(
                            kind=MetricResourceKind.RECONCILIATION,
                            dsp_enabled=dsp_enabled,
                        )

                    await ocean.app.lifecycle_client.notify_resync_finished(
                        resync_id=event.id,
                        integration_id=ocean.config.integration.identifier,
                        integration_type=ocean.config.integration.type,
                    )
                    return True

                success = await self.resync_reconciliation(
                    creation_results,
                    did_fetched_current_state,
                    user_agent_type,
                    app_config,
                    silent,
                )

                async with metric_resource_context(MetricResourceKind.RECONCILIATION):
                    ocean.metrics.sync_state = (
                        SyncState.COMPLETED if success else SyncState.FAILED
                    )
                    ocean.metrics.set_metric(
                        name=MetricType.SUCCESS_NAME,
                        labels=[MetricResourceKind.RECONCILIATION, MetricPhase.RESYNC],
                        value=1 if success else 0,
                    )
                    await ocean.metrics.send_metrics_to_webhook(
                        kind=MetricResourceKind.RECONCILIATION
                    )
                    await ocean.metrics.report_kind_sync_metrics(
                        kind=MetricResourceKind.RECONCILIATION,
                        dsp_enabled=dsp_enabled,
                    )

                if dsp_enabled:
                    if success:
                        await ocean.app.lifecycle_client.notify_resync_finished(
                            resync_id=event.id,
                            integration_id=ocean.config.integration.identifier,
                            integration_type=ocean.config.integration.type,
                        )
                    else:
                        await ocean.app.lifecycle_client.notify_resync_failed(
                            resync_id=event.id,
                            integration_id=ocean.config.integration.identifier,
                            integration_type=ocean.config.integration.type,
                        )

                return success
            finally:
                if lifecycle_poll_task is not None:
                    lifecycle_poll_task.cancel()
                    try:
                        await lifecycle_poll_task
                    except asyncio.CancelledError:
                        pass
                    except Exception as e:
                        logger.warning(
                            "Lifecycle abort poll task failed during cleanup",
                            error=str(e),
                        )
                await ocean.app.cache_provider.clear()
                ocean.port_client.clear_blueprint_cache()
