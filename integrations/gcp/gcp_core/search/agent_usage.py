from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger
from port_ocean.utils.async_http import http_async_client

from gcp_core.cache import cache_coroutine_result
from gcp_core.utils import EXTRA_PROJECT_FIELD, _get_oauth_token

EXTRA_USAGE_FIELD = "__usage"

MONITORING_BASE_URL = "https://monitoring.googleapis.com/v3"
TRACE_BASE_URL = "https://cloudtrace.googleapis.com/v1"
USAGE_SCOPE = "https://www.googleapis.com/auth/cloud-platform"

REQUEST_TIMEOUT: float = 120

# One request per metric: a filter matching more than one is rejected with "TimeSeries
# data are limited to a single metric per request". Each call covers every engine in the
# project, so the cost is per metric rather than per agent.
REQUEST_COUNT_METRIC = "aiplatform.googleapis.com/reasoning_engine/request_count"
REQUEST_LATENCY_METRIC = "aiplatform.googleapis.com/reasoning_engine/request_latencies"

# Cloud Trace pages at 100 and the volume follows how often the agents were called, not
# how many there are, so the page count is capped rather than followed to the end.
TRACE_PAGE_SIZE = 100
MAX_TRACE_PAGES = 20


def _interval(lookback_hours: int) -> tuple[str, str]:
    end = datetime.now(UTC)
    start = end - timedelta(hours=lookback_hours)
    stamp = "%Y-%m-%dT%H:%M:%SZ"
    return start.strftime(stamp), end.strftime(stamp)


def _engine_id(resource_id: str) -> str | None:
    """The numeric id out of a trace's cloud.resource_id.

    The label names the engine by project id while the kind is listed by project number,
    so the shared part is the id itself rather than the whole resource name.
    """
    _, _, tail = resource_id.partition("/reasoningEngines/")
    return tail.split("/")[0] or None


async def _aggregated_metric(
    project_id: str,
    metric_type: str,
    aligner: str,
    reducer: str,
    lookback_hours: int,
    token: str,
) -> dict[str, float]:
    start, end = _interval(lookback_hours)
    params = {
        "filter": f'metric.type="{metric_type}"',
        "interval.startTime": start,
        "interval.endTime": end,
        "aggregation.alignmentPeriod": f"{lookback_hours * 3600}s",
        "aggregation.perSeriesAligner": aligner,
        "aggregation.crossSeriesReducer": reducer,
        "aggregation.groupByFields": "resource.labels.reasoning_engine_id",
    }
    response = await http_async_client.get(
        f"{MONITORING_BASE_URL}/projects/{project_id}/timeSeries",
        headers={"Authorization": f"Bearer {token}"},
        params=params,
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()

    totals: dict[str, float] = {}
    for series in response.json().get("timeSeries", []):
        engine = series["resource"]["labels"].get("reasoning_engine_id")
        points = series.get("points", [])
        if not engine or not points:
            continue
        value = points[0]["value"]
        totals[engine] = float(value.get("int64Value") or value.get("doubleValue") or 0)
    return totals


@cache_coroutine_result()
async def fetch_request_metrics(
    project_id: str, lookback_hours: int
) -> dict[str, dict[str, float]]:
    """Request counts and mean latency per engine, from Cloud Monitoring."""
    token = await _get_oauth_token(USAGE_SCOPE)
    if not token:
        logger.warning("No access token for Cloud Monitoring; skipping agent usage")
        return {}

    counts = await _aggregated_metric(
        project_id,
        REQUEST_COUNT_METRIC,
        "ALIGN_SUM",
        "REDUCE_SUM",
        lookback_hours,
        token,
    )
    # request_latencies is a DISTRIBUTION, which ALIGN_MEAN rejects with a 400; the
    # distribution has to be aligned as a delta and reduced to its mean instead.
    latencies = await _aggregated_metric(
        project_id,
        REQUEST_LATENCY_METRIC,
        "ALIGN_DELTA",
        "REDUCE_MEAN",
        lookback_hours,
        token,
    )

    usage: dict[str, dict[str, float]] = {}
    for engine in set(counts) | set(latencies):
        usage[engine] = {
            "requestCount": counts.get(engine, 0),
            "requestLatencyMs": round(latencies[engine], 2)
            if engine in latencies
            else 0,
        }
    logger.info(f"Read Cloud Monitoring usage for {len(usage)} agent runtimes")
    return usage


@cache_coroutine_result()
async def fetch_token_usage(
    project_id: str, lookback_hours: int
) -> dict[str, dict[str, Any]]:
    """Token counts and model per engine, summed over the traces in the lookback.

    Tokens exist only here: `agentregistry` publishes no metric descriptors and none of
    aiplatform's reasoning_engine metrics counts tokens.
    """
    token = await _get_oauth_token(USAGE_SCOPE)
    if not token:
        logger.warning("No access token for Cloud Trace; skipping token usage")
        return {}

    start, end = _interval(lookback_hours)
    usage: dict[str, dict[str, Any]] = {}
    page_token: str | None = None

    for page in range(MAX_TRACE_PAGES):
        params: dict[str, Any] = {
            "startTime": start,
            "endTime": end,
            "view": "COMPLETE",
            "pageSize": TRACE_PAGE_SIZE,
        }
        if page_token:
            params["pageToken"] = page_token

        response = await http_async_client.get(
            f"{TRACE_BASE_URL}/projects/{project_id}/traces",
            headers={"Authorization": f"Bearer {token}"},
            params=params,
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        body = response.json()

        for trace in body.get("traces", []):
            for span in trace.get("spans", []):
                labels = span.get("labels", {})
                resource_id = labels.get("cloud.resource_id", "")
                engine = _engine_id(resource_id) if resource_id else None
                if not engine:
                    continue
                entry = usage.setdefault(
                    engine, {"inputTokens": 0, "outputTokens": 0, "models": []}
                )
                entry["inputTokens"] += int(labels.get("gen_ai.usage.input_tokens", 0))
                entry["outputTokens"] += int(
                    labels.get("gen_ai.usage.output_tokens", 0)
                )
                model = labels.get("gen_ai.request.model")
                if model and model not in entry["models"]:
                    entry["models"].append(model)

        page_token = body.get("nextPageToken")
        if not page_token:
            break
    else:
        logger.warning(
            f"Stopped reading Cloud Trace for {project_id} at {MAX_TRACE_PAGES} pages; "
            f"token counts cover only the traces read so far"
        )

    logger.info(f"Read Cloud Trace token usage for {len(usage)} agent runtimes")
    return usage


async def enrich_with_usage(
    resources: list[dict[str, Any]],
    include_request_metrics: bool,
    include_token_usage: bool,
    lookback_hours: int,
) -> None:
    """Attach usage to each runtime in place, under `__usage`.

    Enrichment, not inventory: a failed lookup leaves the properties null and the entity
    is still synced. The alternative would let a missing monitoring grant delete a
    customer's agents, which is the opposite of what a usage flag should be able to do.

    Both APIs take the project number, which is what `__project.name` already holds, and
    one call covers every runtime in the project rather than one per agent.
    """
    if not (include_request_metrics or include_token_usage):
        return

    by_project: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for resource in resources:
        project = resource.get(EXTRA_PROJECT_FIELD, {}).get("name")
        if project:
            by_project[project.rsplit("/", 1)[-1]].append(resource)

    for project_id, runtimes in by_project.items():
        metrics: dict[str, dict[str, float]] = {}
        tokens: dict[str, dict[str, Any]] = {}
        try:
            if include_request_metrics:
                metrics = await fetch_request_metrics(project_id, lookback_hours)
            if include_token_usage:
                tokens = await fetch_token_usage(project_id, lookback_hours)
        except Exception as error:
            logger.warning(
                f"Could not read agent usage for project {project_id}, so the usage "
                f"properties are left empty: {error}"
            )
            continue

        for runtime in runtimes:
            engine_id = runtime["name"].rsplit("/", 1)[-1]
            usage = {**metrics.get(engine_id, {}), **tokens.get(engine_id, {})}
            if usage:
                runtime[EXTRA_USAGE_FIELD] = usage
