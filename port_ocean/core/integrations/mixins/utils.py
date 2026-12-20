import asyncio
import hashlib
import json
import os
import re
import socket
import time
import uuid
import warnings
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast
from collections.abc import AsyncGenerator, Awaitable, Callable, Generator

import httpx
from loguru import logger

from port_ocean.clients.dsp.lifecycle_http import (
    _lifecycle_http_client as _dsp_lifecycle_http_client,
)
from port_ocean.clients.port.utils import _http_client as _port_http_client
from port_ocean.config.settings import IntegrationConfiguration
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers import JQEntityProcessor
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.ocean_types import (
    ASYNC_GENERATOR_RESYNC_TYPE,
    RAW_RESULT,
    RESYNC_RESULT,
)
from port_ocean.core.utils.utils import validate_result
from port_ocean.exceptions.core import (
    RawObjectValidationException,
    OceanAbortException,
    KindNotImplementedException,
)
from port_ocean.helpers.metric.metric import MetricType, MetricPhase
from port_ocean.helpers.ssl import resolve_verify_param
from port_ocean.helpers.monitor.monitor import get_monitor
from port_ocean.utils.async_http import _http_client
from port_ocean.core.models import (
    IntegrationFeatureFlag,
    LakehouseDataEntry,
    LakehouseDataEntryBatch,
    LakehouseDataEntryMetadata,
    LakehouseEventType,
    LakehouseOperation,
    ProcessingMode,
)


def collect_export_env_variables(
    variable_names: list[str],
) -> dict[str, str | None] | None:
    """Collect values for explicitly requested environment variable names."""
    if not variable_names:
        return None
    return {name: os.environ.get(name) for name in variable_names}


def build_lakehouse_data_entry(
    *,
    items: list[Any],
    metadata: LakehouseDataEntryMetadata,
    export_env_variables: list[str],
    request: dict[str, Any] | None = None,
    response: dict[str, Any] | None = None,
) -> LakehouseDataEntry:
    """Build a lakehouse data entry, collecting env vars for this bulk."""
    entry: LakehouseDataEntry = {
        "request": request or {},
        "response": response or {},
        "metadata": metadata,
        "items": items,
    }
    environment_data = collect_export_env_variables(export_env_variables)
    if environment_data is not None:
        entry["environment_data"] = environment_data
    return entry


def build_live_event_entry(
    items: list[Any],
    operation: LakehouseOperation,
    resource_index: int,
    resource: ResourceConfig,
    *,
    extraction_timestamp: int | None = None,
) -> LakehouseDataEntry:
    """Build a lakehouse entry for a live-event UPSERT/DELETE payload."""
    return build_lakehouse_data_entry(
        items=items,
        metadata=LakehouseDataEntryMetadata(
            operation=operation,
            resource_index=resource_index,
            extraction_timestamp=(
                extraction_timestamp
                if extraction_timestamp is not None
                else int(time.time() * 1000)
            ),
            selector_hash=selector_hash_from_resource(resource),
        ),
        export_env_variables=resource.selector.export_env_variables,
    )


class _UnsetBatchEventId:
    """Sentinel: omit ``event_id`` so the batch gets a generated UUID."""


_UNSET_BATCH_EVENT_ID = _UnsetBatchEventId()

DSP_PROBE_TIMEOUT_SECONDS = 5.0


async def post_live_event_batch_to_lakehouse(
    *,
    sync_id: str,
    kind: str,
    data_entries: list[LakehouseDataEntry],
    resync_start_time: datetime | None = None,
    event_id: str | None | _UnsetBatchEventId = _UNSET_BATCH_EVENT_ID,
    fatal: bool = False,
) -> bool:
    """Post a LIVE_EVENT lakehouse batch. Shared by live events and raw APIs.

    Returns True if sent (or nothing to send), False if a non-fatal failure was
    swallowed. When ``fatal`` is True (raw APIs), failures propagate so
    callers do not drop the only delivery path.

    ``event_id`` is written onto the batch as-is when provided (including
    ``None``, matching prior live-events behavior). When omitted, a UUID is
    generated for the batch (raw one-shot posts).
    """
    if not data_entries:
        return True

    batch_event_id: str | None
    if isinstance(event_id, _UnsetBatchEventId):
        batch_event_id = str(uuid.uuid4())
    else:
        batch_event_id = event_id
    batch = LakehouseDataEntryBatch(
        event_id=batch_event_id,
        type=LakehouseEventType.LIVE_EVENT.value,
        kind=kind,
        event_type=LakehouseEventType.LIVE_EVENT,
        resync_start_time=resync_start_time,
        extraction_timestamp=int(time.time() * 1000),
        data=data_entries,
    )
    try:
        await ocean.port_client.post_integration_raw_data_batch(sync_id, batch)
    except Exception as e:
        logger.error(
            f"Failed to post live-event lakehouse batch for kind '{kind}': {e}",
            event_id=sync_id,
            kind=kind,
        )
        if fatal:
            raise
        return False
    return True


async def post_raw_kind_to_lakehouse(
    kind: str,
    results: list[dict[Any, Any]],
    operation: LakehouseOperation,
    resource_mappings: list[tuple[int, ResourceConfig]],
    *,
    event_id: str,
    fatal: bool = False,
) -> None:
    """Post raw items for a kind to lakehouse as a LIVE_EVENT batch.

    When ``fatal`` is False, post failures are logged and swallowed. When
    ``fatal`` is True, failures propagate.
    """
    if not results or not resource_mappings:
        return

    extraction_timestamp = int(time.time() * 1000)
    data_entries = [
        build_live_event_entry(
            results,
            operation,
            resource_index,
            resource_config,
            extraction_timestamp=extraction_timestamp,
        )
        for resource_index, resource_config in resource_mappings
    ]
    if await post_live_event_batch_to_lakehouse(
        sync_id=event_id,
        kind=kind,
        data_entries=data_entries,
        fatal=fatal,
    ):
        logger.info(
            f"Posted {len(results)} raw items for kind '{kind}' to lakehouse "
            f"({operation.value})",
            event_id=event_id,
        )


def raw_kind_resource_mappings(
    resources: list[ResourceConfig], kind: str
) -> list[tuple[int, ResourceConfig]]:
    return [
        (index, resource)
        for index, resource in enumerate(resources)
        if resource.kind == kind
    ]


async def post_raw_to_lakehouse_and_should_skip_ocean_core(
    kind: str,
    results: list[dict[Any, Any]],
    operation: LakehouseOperation,
    resource_mappings: list[tuple[int, ResourceConfig]],
) -> bool:
    """Post raw items to lakehouse when enabled. Returns True to skip Ocean-core.

    Posts with a dedicated ``sync_id`` (never the ambient event/resync id) so
    LIVE_EVENT batches are not attributed to an in-flight resync.

    Unlike live events, raw posts are ``fatal`` so a failed lakehouse write
    cannot drop data silently.
    """
    lakehouse_enabled = await is_lakehouse_data_enabled()
    dsp_enabled = await is_dsp_mode_enabled()

    if lakehouse_enabled:
        await post_raw_kind_to_lakehouse(
            kind,
            results,
            operation,
            resource_mappings,
            event_id=str(uuid.uuid4()),
            fatal=dsp_enabled,
        )

    if dsp_enabled and lakehouse_enabled:
        action = "upsert" if operation == LakehouseOperation.UPSERT else "delete"
        logger.debug(
            f"DSP mode active: skipping Ocean-core {action} for "
            f"{operation.value} kind '{kind}' ({len(results)} raw items)"
        )
        return True
    return False


def selector_query_from_resource(resource: ResourceConfig) -> str | None:
    query = getattr(getattr(resource, "selector", None), "query", None)
    if not isinstance(query, str):
        return None

    trimmed = query.strip()
    return trimmed if trimmed else None


def selector_hash_from_selector(selector: str) -> str:
    return hashlib.sha256(selector.encode("utf-8")).hexdigest()


def _selector_without_query(resource: ResourceConfig) -> dict[str, Any] | None:
    selector = getattr(resource, "selector", None)
    if selector is None:
        return None

    if hasattr(selector, "dict"):
        selector_payload = selector.dict(
            by_alias=True, exclude_none=True, exclude_unset=True
        )
    elif isinstance(selector, dict):
        selector_payload = dict(selector)
    else:
        selector_payload = dict(getattr(selector, "__dict__", {}))

    selector_payload.pop("query", None)
    return selector_payload


def selector_hash_from_resource(resource: ResourceConfig) -> str | None:
    selector_without_query = _selector_without_query(resource)
    if selector_without_query is None:
        return None

    normalized_selector = json.dumps(
        selector_without_query, sort_keys=True, separators=(",", ":")
    )
    return selector_hash_from_selector(normalized_selector)


@dataclass(frozen=True)
class FetchUnit:
    """One fetch: the block at ``index`` and, when ``grouped``, every other block of
    its resource. The fetch runs, and reports, under the slot ``{kind}-{index}``."""

    index: int
    resource: ResourceConfig
    grouped: bool = False

    @property
    def kind_identifier(self) -> str:
        return f"{self.resource.kind}-{self.index}"


def _fetch_settings(resource: ResourceConfig) -> tuple[str | None, str, bool]:
    # Integrations may read these while fetching (resource_context), so one fetch can
    # only serve blocks that agree on them. Normalized like the DSP's resourcegroup
    # (an empty itemsToParse is unset, an empty itemsToParseName is "item"), so both
    # sides group the same blocks.
    return (
        resource.port.items_to_parse or None,
        resource.port.items_to_parse_name or "item",
        resource.port.items_to_parse_top_level_transform,
    )


def group_resources_for_fetch(
    resources: list[ResourceConfig], dsp_enabled: bool
) -> list[FetchUnit]:
    """The fetches of a resync, in block order.

    In DSP mode, blocks sharing a ``resource_id`` are one resource: it is fetched once,
    under its first (head) block, and the DSP maps the pages through every block of
    the resource. A resource whose blocks disagree on ``itemsToParse*`` is not grouped:
    each of its blocks is fetched on its own, as are blocks without an id. Outside DSP
    mode every block is fetched on its own, as before.
    """
    if not dsp_enabled:
        return [FetchUnit(index, block) for index, block in enumerate(resources)]

    groups: dict[str, list[int]] = {}
    for index, block in enumerate(resources):
        if block.resource_id:
            groups.setdefault(block.resource_id, []).append(index)

    units: list[FetchUnit] = []
    for index, block in enumerate(resources):
        group = groups.get(block.resource_id or "", [index])
        groupable = (
            len(group) > 1 and len({_fetch_settings(resources[i]) for i in group}) == 1
        )
        if not groupable:
            units.append(FetchUnit(index, block))
        elif group[0] == index:
            units.append(FetchUnit(index, block, grouped=True))
    return units


async def is_lakehouse_data_enabled() -> bool:
    """Lakehouse delivery is always on.

    Deprecated: always returns True and will be removed in an upcoming change.
    """
    return True


async def is_dsp_mode_enabled() -> bool:
    """DSP processing is always on.

    Deprecated: always returns True and will be removed in an upcoming change,
    together with the ocean-core processing path it used to select.
    """
    return True


def warn_if_deprecated_dsp_settings_overridden(
    config: IntegrationConfiguration,
) -> None:
    """Warn once when the deprecated, ignored settings differ from their defaults."""
    with warnings.catch_warnings():
        # Reading a deprecated field warns; the point here is to read it.
        warnings.simplefilter("ignore", DeprecationWarning)
        processing_mode = config.processing_mode
        lakehouse_enabled = config.lakehouse_enabled

    overridden = []
    if processing_mode != ProcessingMode.dsp:
        overridden.append("processing_mode")
    if not lakehouse_enabled:
        overridden.append("lakehouse_enabled")
    if overridden:
        verb = "is" if len(overridden) == 1 else "are"
        logger.warning(
            f"{', '.join(overridden)} {verb} deprecated and ignored: "
            "processing always uses the DSP path"
        )


async def _probe_ingest_endpoint() -> None:
    try:
        attributes = await ocean.port_client.get_ingest_attributes()
        # Authenticate like the real delivery requests, so a 401/403 means the
        # endpoint rejects our credentials and not just anonymous requests.
        headers = await ocean.port_client.auth.headers()
        # Deliberately not ``ocean.port_client.client``: its transport retries
        # connection errors and 5xx responses with a backoff that outlasts the
        # probe bound, which would hide the cause behind the generic timeout.
        async with httpx.AsyncClient(
            timeout=DSP_PROBE_TIMEOUT_SECONDS,
            verify=resolve_verify_param(ocean.config.ssl.port),
        ) as probe_client:
            response = await probe_client.get(attributes["ingestUrl"], headers=headers)
        if response.status_code in (401, 403) or response.status_code >= 500:
            logger.error(
                f"Ingest endpoint rejected the request (HTTP {response.status_code}); "
                "data delivery may fail"
            )
    except (httpx.ConnectError, socket.gaierror) as e:
        logger.error(
            f"Ingest endpoint is unreachable (DNS or connection failure): {e}; "
            "data delivery will fail"
        )
    except Exception as e:
        logger.error(f"Failed to check the ingest endpoint: {e}")


async def _probe_organization_flags() -> None:
    try:
        flags = await ocean.port_client.get_organization_feature_flags()
        required = (
            IntegrationFeatureFlag.LAKEHOUSE_ELIGIBLE,
            IntegrationFeatureFlag.DATA_SOURCE_PROCESSOR_ENABLED,
        )
        missing = [str(flag) for flag in required if flag not in flags]
        if missing:
            logger.error(
                f"Organization feature flags are missing: {', '.join(missing)}"
            )
    except Exception as e:
        logger.error(f"Failed to read organization feature flags: {e}")


async def probe_dsp_prerequisites() -> None:
    """Log an error naming the cause when ingest or the org flags are unavailable.

    Bounded by ``DSP_PROBE_TIMEOUT_SECONDS`` and never raises, so it cannot
    delay or block startup.
    """
    try:
        async with asyncio.timeout(DSP_PROBE_TIMEOUT_SECONDS):
            await _probe_ingest_endpoint()
            await _probe_organization_flags()
    except TimeoutError:
        logger.error(
            f"DSP prerequisites check timed out after {DSP_PROBE_TIMEOUT_SECONDS}s; "
            "ingest endpoint or organization feature flags may be unavailable"
        )
    except Exception as e:
        logger.error(f"Failed to check DSP prerequisites: {e}")


async def is_live_event_payload_logging_enabled() -> bool:
    """Return whether full live-event payload logging is enabled.

    Requires both the integration setting
    ``OCEAN__LIVE_EVENTS__PAYLOAD_LOGGING_ENABLED`` (default false) and the
    organization feature flag ``LIVE_EVENTS_PAYLOAD_LOGGING_ENABLED``. When the
    integration setting is false, Port is not queried for feature flags.
    """
    try:
        if not ocean.config.live_events.payload_logging_enabled:
            return False
        flags = await ocean.port_client.get_organization_feature_flags(
            should_raise=False,
            should_log=False,
        )
        return IntegrationFeatureFlag.LIVE_EVENTS_PAYLOAD_LOGGING_ENABLED in flags
    except Exception as e:
        logger.bind(local_only=True).warning(
            f"Failed to check live event payload logging settings, assuming disabled: {e}"
        )
        return False


async def is_redis_live_events_enabled() -> bool:
    """Check if live events should be consumed from a Redis stream.

    Gated by the integration-level
    ``OCEAN__LIVE_EVENTS__IS_REDIS_STREAM_CONSUMER_ENABLED`` setting (default false)
    and whether the organization is blocked.
    Errors are swallowed so this never blocks core flows.

    Returns:
        bool: True when Redis stream consumption is enabled, False otherwise.
    """
    try:
        if not ocean.config.live_events.is_redis_stream_consumer_enabled:
            return False
        if await ocean.port_client.is_organization_blocked():
            return False
        return True
    except Exception as e:
        logger.bind(local_only=True).warning(
            f"Failed to check Redis live events settings, assuming disabled: {e}"
        )
        return False


def extract_jq_deletion_path_revised(jq_expression: str) -> str | None:
    """
    Revised function to extract a simple path suitable for del() by analyzing pipe segments.
    """
    expr = jq_expression.strip()

    # 1. Handle surrounding parentheses and extract the main chain
    if expr.startswith("("):
        match_paren = re.match(r"\((.*?)\)", expr, re.DOTALL)
        if match_paren:
            chain = match_paren.group(1).strip()
        else:
            return None
    else:
        chain = expr

    # 2. Split the chain by the main pipe operator (excluding pipes inside quotes or brackets,
    # but for simplicity here, we split naively and check segments)
    segments = chain.split("|")

    # 3. Analyze each segment for a simple path
    for segment in segments:
        segment = segment.strip()

        # Ignore variable assignment segments like '. as $root'
        if re.match(r"^\.\s+as\s+\$\w+", segment):
            continue

        # Ignore identity and variable access like '.' or '$items'
        if segment == "." or segment.startswith("$"):
            continue

        # Look for the first genuine path accessor (e.g., .key, .[index], .key.nested, .key[0])
        # This regex looks for a starting dot and follows it with path components
        # (alphanumeric keys or bracketed accessors, where brackets can follow words directly)
        # Pattern: Start with .word or .[index], then optionally more:
        #   - .word (dot followed by word)
        #   - [index] (bracket directly after word, no dot)
        #   - .[index] (dot followed by bracket)
        path_match = re.match(
            r"(\.[\w]+|\.\[[^\]]+\])(\.[\w]+|\[[^\]]+\]|\.\[[^\]]+\])*", segment
        )

        if path_match:
            path = path_match.group(0).strip()

            # If the path is immediately followed by a simple fallback (// value),
            # we consider the path complete.
            if re.search(r"\s*//\s*(\[\]|null|\.|\{.*?\})", segment):
                return path

            # If the path is just a path segment followed by nothing or the end of a complex
            # expression (like .file.content.raw) we return it.
            return path

    # Default case: No suitable path found after checking all segments
    return None


@contextmanager
def resync_error_handling() -> Generator[None, None, None]:
    try:
        yield
    except RawObjectValidationException as error:
        err_msg = f"Failed to validate raw data for returned data from resync function, error: {error}"
        logger.exception(err_msg)
        raise OceanAbortException(err_msg) from error
    except StopAsyncIteration:
        raise
    except OceanAbortException:
        raise
    except Exception as error:
        err_msg = f"Failed to execute resync function, error: {error}"
        logger.exception(err_msg)
        raise OceanAbortException(err_msg) from error


async def resync_function_wrapper(
    fn: Callable[[str], Awaitable[RAW_RESULT]],
    kind: str,
    send_raw_data_examples_amount: int = 0,
) -> RAW_RESULT:
    with resync_error_handling():
        results = validate_result(await fn(kind))
        await send_raw_data_examples(results, kind, send_raw_data_examples_amount)
        return results


async def handle_items_to_parse(
    result: RAW_RESULT,
    items_to_parse_name: str,
    items_to_parse: str | None = None,
    items_to_parse_top_level_transform: bool = True,
) -> AsyncGenerator[list[dict[str, Any]], None]:
    delete_target = extract_jq_deletion_path_revised(items_to_parse) or "."
    jq_expression = f". | del({delete_target})"
    batch_size = ocean.config.yield_items_to_parse_batch_size

    entity_processor = cast(JQEntityProcessor, ocean.app.integration.entity_processor)

    for item in result:
        items_to_parse_data = await entity_processor._search(item, items_to_parse)
        if items_to_parse_top_level_transform:
            transformed = await entity_processor._search(item, jq_expression)
            if transformed is None:
                logger.warning(
                    f"Top-level transform '{jq_expression}' returned None for item, skipping..."
                )
                continue
            item = transformed
        if not isinstance(items_to_parse_data, list):
            logger.warning(
                f"Failed to parse items for JQ expression {items_to_parse}, Expected list but got {type(items_to_parse_data)}."
                f" Skipping..."
            )
            continue
        batch = []
        for parsed_item in items_to_parse_data:
            if len(batch) >= batch_size:
                yield batch
                batch = []
            merged_item = {**item}
            merged_item[items_to_parse_name] = parsed_item
            batch.append(merged_item)
        if batch:
            yield batch


async def send_raw_data_examples(result: RAW_RESULT, kind: str, amount: int) -> int:
    if amount <= 0 or not result:
        return 0

    examples_to_send = [item.copy() for item in result[:amount]]
    try:
        await ocean.port_client.ingest_integration_kind_examples(
            kind, examples_to_send, should_log=False
        )
        return len(examples_to_send)
    except Exception as ex:
        logger.warning(
            f"Failed to send raw data example {ex}",
            exc_info=True,
        )
        return 0


async def resync_generator_wrapper(
    fn: Callable[[str], ASYNC_GENERATOR_RESYNC_TYPE],
    kind: str,
    items_to_parse_name: str,
    items_to_parse: str | None = None,
    items_to_parse_top_level_transform: bool = True,
    send_raw_data_examples_amount: int = 0,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    generator = fn(kind)
    errors = []
    remaining_examples_to_send = send_raw_data_examples_amount
    try:
        while True:
            try:
                with resync_error_handling():
                    result = validate_result(await anext(generator))
                    sent_examples = await send_raw_data_examples(
                        result, kind, remaining_examples_to_send
                    )
                    remaining_examples_to_send = max(
                        0, remaining_examples_to_send - sent_examples
                    )

                    # Deprecated: ocean-core processing path, never taken now; will be removed in an upcoming change.
                    if items_to_parse and not await is_dsp_mode_enabled():
                        items_to_parse_generator = handle_items_to_parse(
                            result,
                            items_to_parse_name,
                            items_to_parse,
                            items_to_parse_top_level_transform,
                        )
                        del result
                        async for batch in items_to_parse_generator:
                            yield batch
                    else:
                        yield result

            except OceanAbortException as error:
                errors.append(error)
                ocean.metrics.inc_metric(
                    name=MetricType.OBJECT_COUNT_NAME,
                    labels=[
                        ocean.metrics.current_resource_kind(),
                        MetricPhase.EXTRACT,
                        MetricPhase.ExtractResult.FAILED,
                    ],
                    value=1,
                )
    except StopAsyncIteration:
        if errors:
            raise ExceptionGroup(
                "At least one of the resync generator iterations failed", errors
            )


def unsupported_kind_response(
    kind: str, available_resync_kinds: list[str]
) -> tuple[RESYNC_RESULT, list[Exception]]:
    logger.error(f"Kind {kind} is not supported in this integration")
    return [], [KindNotImplementedException(kind, available_resync_kinds)]


def clear_http_client_context() -> None:
    try:
        while _http_client.top is not None:
            _http_client.pop()
    except (RuntimeError, AttributeError):
        pass

    try:
        while _port_http_client.top is not None:
            _port_http_client.pop()
    except (RuntimeError, AttributeError):
        pass

    try:
        while _dsp_lifecycle_http_client.top is not None:
            _dsp_lifecycle_http_client.pop()
    except (RuntimeError, AttributeError):
        pass


def start_kind_tracking(kind: str) -> None:
    monitor = get_monitor()
    monitor.start_kind_tracking(kind)


def stop_kind_tracking(kind: str) -> None:
    monitor = get_monitor()
    monitor.stop_kind_tracking(kind)
    stats = monitor.get_kind_stats(kind)
    if stats.sample_count > 0:
        # Report CPU metrics
        ocean.metrics.set_metric(MetricType.CPU_MAX_NAME, [kind], stats.cpu.cpu_max)
        ocean.metrics.set_metric(
            MetricType.CPU_MEDIAN_NAME, [kind], stats.cpu.cpu_median
        )
        ocean.metrics.set_metric(MetricType.CPU_AVG_NAME, [kind], stats.cpu.cpu_avg)
        # Report memory metrics
        ocean.metrics.set_metric(
            MetricType.MEMORY_MAX_NAME, [kind], stats.memory.memory_max
        )
        ocean.metrics.set_metric(
            MetricType.MEMORY_MEDIAN_NAME,
            [kind],
            stats.memory.memory_median,
        )
        ocean.metrics.set_metric(
            MetricType.MEMORY_AVG_NAME, [kind], stats.memory.memory_avg
        )
        # Report latency metrics
        ocean.metrics.set_metric(
            MetricType.LATENCY_MAX_NAME,
            [kind],
            stats.latency.latency_max,
        )
        ocean.metrics.set_metric(
            MetricType.LATENCY_MEDIAN_NAME,
            [kind],
            stats.latency.latency_median,
        )
        ocean.metrics.set_metric(
            MetricType.LATENCY_AVG_NAME,
            [kind],
            stats.latency.latency_avg,
        )
    # Report response size metrics (always report, even if no requests)
    ocean.metrics.set_metric(
        MetricType.RESPONSE_SIZE_TOTAL_NAME,
        [kind],
        stats.response_size.response_size_total,
    )
    ocean.metrics.set_metric(
        MetricType.RESPONSE_SIZE_AVG_NAME,
        [kind],
        stats.response_size.response_size_avg,
    )
    ocean.metrics.set_metric(
        MetricType.RESPONSE_SIZE_MEDIAN_NAME,
        [kind],
        stats.response_size.response_size_median,
    )
    monitor.cleanup_kind_tracking(kind)
