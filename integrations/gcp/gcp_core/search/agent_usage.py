from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple, TypedDict

import httpx
from loguru import logger
from port_ocean.utils.async_http import http_async_client

from gcp_core.cache import cache_coroutine_result
from gcp_core.helpers.access_token import AccessToken
from gcp_core.search.paginated_query import DEFAULT_REQUEST_TIMEOUT
from gcp_core.utils import (
    CLOUD_PLATFORM_SCOPE,
    EXTRA_PROJECT_FIELD,
    EXTRA_USAGE_FIELD,
)

MONITORING_BASE_URL = "https://monitoring.googleapis.com/v3"
TRACE_BASE_URL = "https://cloudtrace.googleapis.com/v1"

_access_token = AccessToken(CLOUD_PLATFORM_SCOPE)

# Unlimited: the only limiter available here is the Cloud Asset one every kind without
# its own arm falls back to, and these read Monitoring and Trace. The call count is
# bounded instead, two requests per project plus at most MAX_TRACE_PAGES.


class _Metric(NamedTuple):
    """One Cloud Monitoring read.

    The aligner belongs to the metric: `request_count` is an INT64 counter and
    `request_latencies` a DISTRIBUTION, which rejects ALIGN_MEAN with a 400.
    """

    type: str
    aligner: str
    reducer: str


# One request per metric: a filter matching more than one is rejected with "TimeSeries
# data are limited to a single metric per request". Each covers every engine in the
# project.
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

# Trace volume follows how often the agents were called, not how many there are, so the
# read is bounded rather than followed to the end. The API returns fewer than pageSize
# and still hands back a token - 3 against a page of 100, 10 against a page of 1000 over
# the same window - so a bigger page buys fewer requests for the same traces, and the cap
# counts requests rather than traces. Twenty is a chosen ceiling, not a measured one; the
# warning below says when it truncates a total.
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
    """The numeric id out of a trace's cloud.resource_id.

    The label names the engine by project id while the kind is listed by project number,
    so only the id itself is shared between them.
    """
    _, _, tail = resource_id.partition("/reasoningEngines/")
    return tail.split("/")[0] or None


def _point_value(point: dict[str, Any]) -> float:
    value = point["value"]
    if "int64Value" in value:
        return float(value["int64Value"])
    return float(value.get("doubleValue", 0))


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
    token = await _access_token.get()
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
    """Token counts and models per engine, summed over the traces in the lookback.

    Tokens exist only here: none of aiplatform's reasoning_engine metrics counts them.
    """
    token = await _access_token.get()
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
            f"Stopped reading Cloud Trace for {project_id} at {MAX_TRACE_PAGES} pages; "
            f"token counts cover only the traces read so far"
        )

    logger.info(f"Read Cloud Trace token usage for {len(usage)} agent runtimes")
    return usage


def _record_span(usage: dict[str, TokenUsage], labels: dict[str, str]) -> None:
    engine = _engine_id(labels.get("cloud.resource_id", ""))
    if not engine:
        return
    entry = usage.setdefault(
        engine, {"inputTokens": 0, "outputTokens": 0, "models": []}
    )
    entry["inputTokens"] += int(labels.get("gen_ai.usage.input_tokens", 0))
    entry["outputTokens"] += int(labels.get("gen_ai.usage.output_tokens", 0))
    model = labels.get("gen_ai.request.model")
    if model and model not in entry["models"]:
        entry["models"].append(model)


async def _read(lookup: Any, what: str) -> Any:
    """Run one usage lookup, or give up on it alone.

    The two lookups need permissions from different roles, so holding one and not the
    other is ordinary rather than exceptional: a failure here must not discard the result
    the other one already returned.
    """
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

    Enrichment, not inventory: a failed lookup leaves the properties null and the entity
    is still synced. An escaping error would not delete anything — `_resync_reconciliation`
    skips the delete phase for the whole run once any kind errors — it would fail this
    kind's resync and stall every other kind's reconciliation behind it, over an opt-in
    property. The catch covers the parse as well as the request, since the token labels
    are strings an exporter wrote.

    Both APIs take the project number, which is what `__project.name` holds, and one
    call covers every runtime in the project.
    """
    if not (include_request_metrics or include_token_usage):
        return

    by_project: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for resource in resources:
        project = resource.get(EXTRA_PROJECT_FIELD, {}).get("name")
        if project:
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
