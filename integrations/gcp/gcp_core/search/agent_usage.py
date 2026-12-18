from collections import defaultdict
from collections.abc import Awaitable
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple, TypedDict, TypeVar

import httpx
from loguru import logger
from port_ocean.utils.async_http import http_async_client

from gcp_core.cache import cache_coroutine_result
from gcp_core.search.paginated_query import DEFAULT_REQUEST_TIMEOUT
from gcp_core.utils import (
    cloud_platform_token,
    EXTRA_PROJECT_FIELD,
    EXTRA_USAGE_FIELD,
)

MONITORING_BASE_URL = "https://monitoring.googleapis.com/v3"
TRACE_BASE_URL = "https://cloudtrace.googleapis.com/v1"

_Usage = TypeVar("_Usage")

# No limiter: the only one available paces Cloud Asset, and these read Monitoring and Trace.


class _Metric(NamedTuple):
    """One Cloud Monitoring read. A DISTRIBUTION metric rejects ALIGN_MEAN with a 400."""

    type: str
    aligner: str
    reducer: str


# One request per metric: a filter matching more than one is rejected.
REQUEST_COUNT = _Metric(
    "aiplatform.googleapis.com/reasoning_engine/request_count",
    "ALIGN_SUM",
    "REDUCE_SUM",
)
REQUEST_LATENCY = _Metric(
    "aiplatform.googleapis.com/reasoning_engine/request_latencies",
    "ALIGN_DELTA",
    "REDUCE_MEAN",
)

# Trace volume follows how often the agents were called, so the read is capped.
TRACE_PAGE_SIZE = 1000
MAX_TRACE_PAGES = 20

AGENT_TRACE_FILTER = "label:cloud.resource_id"


class RequestMetrics(TypedDict):
    requestCount: int
    requestLatencyMs: float


class TokenUsage(TypedDict):
    inputTokens: int
    outputTokens: int
    models: list[str]


def _interval(lookback_hours: int) -> tuple[str, str]:
    end = datetime.now(UTC)
    start = end - timedelta(hours=lookback_hours)
    stamp = "%Y-%m-%dT%H:%M:%SZ"
    return start.strftime(stamp), end.strftime(stamp)


def _engine_id(resource_id: str) -> str | None:
    """The engine id out of a trace label, the only part it shares with the kind."""
    _, _, tail = resource_id.partition("/reasoningEngines/")
    return tail.split("/")[0] or None


def _point_value(point: dict[str, Any]) -> float:
    """Monitoring computes and types these, so a shape that is not one of the two the
    aligners produce is read as a failed lookup rather than defaulted to zero."""
    value = point["value"]
    if "int64Value" in value:
        return float(value["int64Value"])
    return float(value["doubleValue"])


async def _aggregated_metric(
    project_id: str, metric: _Metric, lookback_hours: int, token: str
) -> dict[str, float]:
    """One metric, summed or averaged per engine over the whole lookback window."""
    start, end = _interval(lookback_hours)
    params = {
        "filter": f'metric.type="{metric.type}"',
        "interval.startTime": start,
        "interval.endTime": end,
        "aggregation.alignmentPeriod": f"{lookback_hours * 3600}s",
        "aggregation.perSeriesAligner": metric.aligner,
        "aggregation.crossSeriesReducer": metric.reducer,
        "aggregation.groupByFields": "resource.labels.reasoning_engine_id",
    }
    totals: dict[str, float] = {}
    page_token: str | None = None

    while True:
        if page_token:
            params["pageToken"] = page_token
        response = await http_async_client.get(
            f"{MONITORING_BASE_URL}/projects/{project_id}/timeSeries",
            headers={"Authorization": f"Bearer {token}"},
            params=params,
            timeout=DEFAULT_REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        body = response.json()

        for series in body.get("timeSeries", []):
            engine = series["resource"]["labels"].get("reasoning_engine_id")
            points = series.get("points", [])
            if engine and points:
                totals[engine] = _point_value(points[0])
            else:
                logger.debug(
                    f"Skipping a {metric.type} series with no engine or points"
                )

        page_token = body.get("nextPageToken")
        if not page_token:
            return totals


@cache_coroutine_result()
async def fetch_request_metrics(
    project_id: str, lookback_hours: int
) -> dict[str, RequestMetrics]:
    """Request counts and mean latency per engine, from Cloud Monitoring."""
    token = await cloud_platform_token.get()
    if not token:
        logger.warning("No access token for Cloud Monitoring; skipping agent usage")
        return {}

    counts = await _aggregated_metric(project_id, REQUEST_COUNT, lookback_hours, token)
    latencies = await _aggregated_metric(
        project_id, REQUEST_LATENCY, lookback_hours, token
    )

    usage: dict[str, RequestMetrics] = {
        engine: {
            "requestCount": int(counts.get(engine, 0)),
            "requestLatencyMs": round(latencies.get(engine, 0), 2),
        }
        for engine in set(counts) | set(latencies)
    }
    logger.info(f"Read Cloud Monitoring usage for {len(usage)} agent runtimes")
    return usage


@cache_coroutine_result()
async def fetch_token_usage(
    project_id: str, lookback_hours: int
) -> dict[str, TokenUsage]:
    """Token counts and models per engine. Cloud Trace is the only place GCP records them."""
    token = await cloud_platform_token.get()
    if not token:
        logger.warning("No access token for Cloud Trace; skipping token usage")
        return {}

    start, end = _interval(lookback_hours)
    usage: dict[str, TokenUsage] = {}
    page_token: str | None = None
    page = 0

    while page < MAX_TRACE_PAGES:
        params: dict[str, Any] = {
            "startTime": start,
            "endTime": end,
            "view": "COMPLETE",
            "pageSize": TRACE_PAGE_SIZE,
            "filter": AGENT_TRACE_FILTER,
        }
        if page_token:
            params["pageToken"] = page_token

        response = await http_async_client.get(
            f"{TRACE_BASE_URL}/projects/{project_id}/traces",
            headers={"Authorization": f"Bearer {token}"},
            params=params,
            timeout=DEFAULT_REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        body = response.json()
        page += 1

        for trace in body.get("traces", []):
            for span in trace.get("spans", []):
                _record_span(usage, span.get("labels", {}))

        page_token = body.get("nextPageToken")
        if not page_token:
            break

    if page_token:
        logger.warning(
            f"Cloud Trace holds more than {MAX_TRACE_PAGES} pages of traces for "
            f"{project_id}; dropping token usage rather than reporting an undercount"
        )
        return {}

    logger.info(f"Read Cloud Trace token usage for {len(usage)} agent runtimes")
    return usage


def _record_span(usage: dict[str, TokenUsage], labels: dict[str, str]) -> None:
    engine = _engine_id(labels.get("cloud.resource_id", ""))
    if not engine:
        return
    entry = usage.setdefault(
        engine, {"inputTokens": 0, "outputTokens": 0, "models": []}
    )
    # Most spans carry no token labels at all; every one that does is an integer.
    entry["inputTokens"] += int(labels.get("gen_ai.usage.input_tokens", 0))
    entry["outputTokens"] += int(labels.get("gen_ai.usage.output_tokens", 0))
    model = labels.get("gen_ai.request.model")
    if model and model not in entry["models"]:
        entry["models"].append(model)


async def _read(lookup: Awaitable[dict[str, _Usage]], what: str) -> dict[str, _Usage]:
    """Run one usage lookup, or give up on it alone: each needs its own permission."""
    try:
        return await lookup
    except (httpx.HTTPError, KeyError, ValueError) as error:
        logger.warning(f"Could not read {what}, left empty: {error}")
        return {}


async def enrich_with_usage(
    resources: list[dict[str, Any]],
    *,
    include_request_metrics: bool,
    include_token_usage: bool,
    lookback_hours: int,
) -> None:
    """Attach usage to each runtime in place, under `__usage`.

    Enrichment, not inventory: a failed lookup leaves the properties null and the entity is
    still synced, rather than failing this kind's resync over an opt-in property.

    Both APIs take the project number, which is what `__project.name` holds, and one call
    covers every runtime in the project.
    """
    if not (include_request_metrics or include_token_usage):
        return

    by_project: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for resource in resources:
        project = resource[EXTRA_PROJECT_FIELD]["name"]
        by_project[project.rsplit("/", 1)[-1]].append(resource)

    for project_id, runtimes in by_project.items():
        metrics: dict[str, RequestMetrics] = {}
        tokens: dict[str, TokenUsage] = {}
        if include_request_metrics:
            metrics = await _read(
                fetch_request_metrics(project_id, lookback_hours),
                f"Cloud Monitoring metrics for project {project_id}",
            )
        if include_token_usage:
            tokens = await _read(
                fetch_token_usage(project_id, lookback_hours),
                f"Cloud Trace token usage for project {project_id}",
            )

        for runtime in runtimes:
            engine_id = runtime["name"].rsplit("/", 1)[-1]
            usage = {**metrics.get(engine_id, {}), **tokens.get(engine_id, {})}
            if usage:
                runtime[EXTRA_USAGE_FIELD] = usage
