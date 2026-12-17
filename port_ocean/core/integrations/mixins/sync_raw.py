import asyncio
import time
from datetime import datetime, timedelta, UTC
import inspect
import typing
from typing import Any, cast
from collections.abc import Callable, Awaitable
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
    post_raw_to_lakehouse,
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
    gather_and_split_errors_from_results,
    zip_and_sum,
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
from port_ocean.helpers.metric.utils import TimeMetric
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

    @TimeMetric(MetricPhase.RESYNC)
    async def _register_in_batches(
        self,
        resource_config: ResourceConfig,
        user_agent_type: UserAgentType,
        index: int,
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

            for result in results:
                if isinstance(result, dict):
                    raw_results.append(result)
                else:
                    async_generators.append(result)

            buffer = LakehouseBuffer(
                sync_id=event.id,
                kind=resource_config.kind,
                resync_start_time=event.attributes.get("resync_start_time"),
                event_type=LakehouseEventType.RESYNC,
                flush_interval_seconds=ocean.config.lakehouse_buffer_interval_seconds,
                max_buffer_count=ocean.config.lakehouse_buffer_max_count,
                fatal=True,
            )

            logger.info(
                "Extract phase complete",
                raw_items=len(raw_results),
                async_generators=len(async_generators),
            )

        number_of_raw_results = 0

        if raw_results:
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
            number_of_raw_results += len(raw_results)

        for generator in async_generators:
            try:
                async for items in generator:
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
            except* OceanAbortException as error:
                ocean.metrics.sync_state = SyncState.FAILED
                errors.append(error)

        await buffer.flush()

        logger.info(
            f"Finished extracting kind: {resource_config.kind}-{resource.resource.index}, {number_of_raw_results} raw results handed off"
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

        return [], errors

    async def register_raw(
        self,
        kind: str,
        results: list[dict[Any, Any]],
        user_agent_type: UserAgentType,
    ) -> list[Entity]:
        """Register raw entities of a specific kind.

        The raw items are posted to the lakehouse, where the DSP transforms and
        loads them.

        Args:
            kind (str): The kind of raw entities being registered.
            results (list[dict[Any, Any]]): The raw entity results to be registered.
            user_agent_type (UserAgentType): The type of user agent.

        Returns:
            list[Entity]: Always empty; processing happens in the DSP.
        """
        logger.info(f"Registering state for {kind}")
        config = await self.port_app_config_handler.get_port_app_config()
        resource_mappings = raw_kind_resource_mappings(config.resources, kind)

        if resource_mappings:
            await post_raw_to_lakehouse(
                kind, results, LakehouseOperation.UPSERT, resource_mappings
            )
        return []

    async def unregister_raw(
        self,
        kind: str,
        results: list[dict[Any, Any]],
        user_agent_type: UserAgentType,
    ) -> list[Entity]:
        """Unregister raw entities of a specific kind.

        The raw items are posted to the lakehouse as DELETE, where the DSP
        processes them.

        Args:
            kind (str): The kind of raw entities being unregistered.
            results (list[dict[Any, Any]]): The raw entity results to be unregistered.
            user_agent_type (UserAgentType): The type of user agent.

        Returns:
            list[Entity]: Always empty; processing happens in the DSP.
        """
        logger.info(f"Unregistering state for {kind}")
        config = await self.port_app_config_handler.get_port_app_config()
        resource_mappings = raw_kind_resource_mappings(config.resources, kind)

        if resource_mappings:
            await post_raw_to_lakehouse(
                kind, results, LakehouseOperation.DELETE, resource_mappings
            )
        return []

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

            resync_id = ocean.metrics.event_id
            if resync_id:
                await ocean.app.lifecycle_client.notify_started(
                    event_id=resync_id,
                    integration_id=ocean.config.integration.identifier,
                    integration_type=ocean.config.integration.type,
                    granularity=GranularityType.KIND,
                    kind_identifier=resource_kind_id,
                )

            task = asyncio.create_task(
                self._register_in_batches(resource, user_agent_type, index, grouped)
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
                if resync_id:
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

            if resync_id:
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

    async def _run_resync_complete_hooks(self) -> None:
        """Run the functions registered with `on_resync_complete`."""
        logger.info("Executing resync_complete hooks")

        for resync_complete_fn in self.event_strategy.resync_complete:
            try:
                await resync_complete_fn()
            except Exception:
                # Hooks run after the resync is done, so a failing hook must not
                # change the resync result or stop the remaining hooks.
                logger.exception(
                    f"resync_complete hook {getattr(resync_complete_fn, '__name__', resync_complete_fn)} failed"
                )

        logger.info("Finished executing resync_complete hooks")

    async def _handle_resync_abortion(
        self,
        creation_results: list[tuple[list[Entity], list[Exception]]],
        fetch_units: list[FetchUnit],
    ) -> None:
        """Handle resync abortion by updating metrics for runtime, pending resources, and reconciliation.

        Args:
            creation_results: Results of the fetch units processed so far
            fetch_units: The resync's fetch units, in processing order
        """
        async with metric_resource_context(MetricResourceKind.RUNTIME):
            ocean.metrics.sync_state = SyncState.ABORTED
            await ocean.metrics.send_metrics_to_webhook(kind=MetricResourceKind.RUNTIME)

        for pending_unit in fetch_units[len(creation_results) :]:
            pending_kind_id = pending_unit.kind_identifier
            async with metric_resource_context(pending_kind_id):
                ocean.metrics.sync_state = SyncState.ABORTED
                await ocean.metrics.send_metrics_to_webhook(kind=pending_kind_id)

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
            run_started_at_monotonic = time.monotonic()
            kinds_succeeded = 0
            kind_identifier: str | None = None
            kinds_total = 0
            try:
                app_config = await self.port_app_config_handler.get_port_app_config(
                    use_cache=False
                )

                # A grouped resource syncs under its head block, with the head's cursor.
                incremental_units = [
                    unit
                    for unit in group_resources_for_fetch(app_config.resources)
                    if self.event_strategy.incremental.get(unit.resource.kind)
                    or self.event_strategy.incremental.get(None)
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
                run_started_at = datetime.now(UTC)
                kinds_total = len(incremental_units)

                await ocean.app.lifecycle_client.notify_resync_started(
                    resync_id=event.id,
                    integration_id=ocean.config.integration.identifier,
                    integration_type=ocean.config.integration.type,
                    started_at=datetime.now(UTC),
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
                        await ocean.app.lifecycle_client.notify_resync_failed(
                            resync_id=event.id,
                            integration_id=ocean.config.integration.identifier,
                            integration_type=ocean.config.integration.type,
                        )
                        return
                    kinds_succeeded += 1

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
            _ (dict[Any, Any] | None): Unused parameter.
            trigger_type (TriggerType): The type of trigger for the synchronization.
            user_agent_type (UserAgentType): The type of user agent.
            silent (bool): Whether to raise exceptions or handle them silently.
        """
        logger.info("Resync was triggered")

        async with event_context(
            EventType.RESYNC,
            trigger_type=trigger_type,
            attributes={"resync_start_time": datetime.now(UTC)},
        ):
            ocean.metrics.event_id = event.id

            # If a resync is triggered due to a mappings change, we want to make sure that we have the updated version
            # rather than the old cache
            app_config = await self.port_app_config_handler.get_port_app_config(
                use_cache=False
            )
            if not app_config.resources:
                logger.info(
                    "Port app config has no resources configured; "
                    "skipping resync as no-op until mapping is configured"
                )
                await ocean.app.lifecycle_client.notify_resync_started(
                    resync_id=event.id,
                    integration_id=ocean.config.integration.identifier,
                    integration_type=ocean.config.integration.type,
                    started_at=datetime.now(UTC),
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

            # A grouped resource is fetched once, under its head block's slot.
            fetch_units = group_resources_for_fetch(app_config.resources)
            kinds = [unit.kind_identifier for unit in fetch_units]
            ocean.metrics.initialize_metrics(kinds)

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

            # Clear cache
            await ocean.app.cache_provider.clear()
            ocean.port_client.clear_blueprint_cache()

            await ocean.app.lifecycle_client.notify_resync_started(
                resync_id=event.id,
                integration_id=ocean.config.integration.identifier,
                integration_type=ocean.config.integration.type,
                started_at=datetime.now(UTC),
                mapping=app_config.to_dsp_lifecycle_mapping(),
                sync_type=SyncType.FULL_SYNC.value,
            )
            lifecycle_poll_task = asyncio.create_task(
                self._poll_for_lifecycle_abort(event.id)
            )

            try:
                # Execute resync_start hooks
                for resync_start_fn in self.event_strategy.resync_start:
                    await resync_start_fn()

            except httpx.HTTPError as e:
                logger.warning(
                    "A resync_start hook failed with an HTTP error. "
                    f"Error: {e}\n"
                    f"Response status code: {e.response.status_code if isinstance(e, httpx.HTTPStatusError) else None}\n"
                    f"Response content: {e.response.text if isinstance(e, httpx.HTTPStatusError) else None}\n"
                )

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
                await self._handle_resync_abortion(creation_results, fetch_units)
                await ocean.app.lifecycle_client.notify_resync_aborted(
                    resync_id=event.id,
                    integration_id=ocean.config.integration.identifier,
                    integration_type=ocean.config.integration.type,
                )
                raise
            except Exception as e:
                logger.error(f"Error in resync: {e}")
                await self._handle_resync_abortion(creation_results, fetch_units)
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

                async with metric_resource_context(MetricResourceKind.RECONCILIATION):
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

                await ocean.app.lifecycle_client.notify_resync_finished(
                    resync_id=event.id,
                    integration_id=ocean.config.integration.identifier,
                    integration_type=ocean.config.integration.type,
                )
                _, kind_errors = zip_and_sum(creation_results) or ([], [])
                if kind_errors:
                    logger.warning(
                        "Skipping resync_complete hooks, "
                        f"{len(kind_errors)} kind errors were reported during the resync"
                    )
                else:
                    await self._run_resync_complete_hooks()
                return True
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
