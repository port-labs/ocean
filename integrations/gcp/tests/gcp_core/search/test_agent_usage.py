from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import port_ocean.context.ocean as ocean_module
import pytest
from port_ocean.context.event import EventType, event_context
from port_ocean.context.ocean import PortOceanContext, initialize_port_ocean_context

PROJECT_NUMBER = "308151239094"
ENGINE = "684115035290599424"


@pytest.fixture(autouse=True)
def mock_ocean_context() -> Generator[None, None, None]:
    mock_app = MagicMock()
    mock_app.config.integration.config = {"search_all_resources_per_minute_quota": 100}
    mock_app.cache_provider = AsyncMock()
    mock_app.cache_provider.get.return_value = None
    initialize_port_ocean_context(mock_app)
    yield
    ocean_module._port_ocean = PortOceanContext(None)


@pytest.fixture
def usage(mock_ocean_context: None) -> Any:
    import gcp_core.search.agent_usage

    return gcp_core.search.agent_usage


def response(body: dict[str, Any]) -> MagicMock:
    page = MagicMock(spec=httpx.Response)
    page.json.return_value = body
    return page


def runtime(engine_id: str) -> dict[str, Any]:
    return {
        "name": f"projects/{PROJECT_NUMBER}/locations/us-east1/reasoningEngines/{engine_id}",
        "__project": {"name": f"projects/{PROJECT_NUMBER}"},
    }


@pytest.mark.asyncio
async def test_both_flags_off_makes_no_calls(usage: Any) -> None:
    """The whole tier is opt-in because each half needs a permission the documented
    runtime roles do not grant."""
    get = AsyncMock()
    with patch.object(usage.http_async_client, "get", get):
        async with event_context(EventType.RESYNC):
            runtimes = [runtime(ENGINE)]
            await usage.enrich_with_usage(
                runtimes,
                include_request_metrics=False,
                include_token_usage=False,
                lookback_hours=24,
            )

    assert get.await_count == 0
    assert usage.EXTRA_USAGE_FIELD not in runtimes[0]


@pytest.mark.asyncio
async def test_a_failed_lookup_leaves_the_runtime_synced(usage: Any) -> None:
    """Usage is enrichment. An escaping error fails this kind and stalls every other
    kind's reconciliation behind it, over a property that defaults to off."""
    failing = MagicMock(spec=httpx.Response)
    failing.raise_for_status.side_effect = httpx.HTTPStatusError(
        "403", request=MagicMock(), response=MagicMock()
    )
    with (
        patch.object(
            usage.cloud_platform_token, "get", AsyncMock(return_value="token")
        ),
        patch.object(usage.http_async_client, "get", AsyncMock(return_value=failing)),
    ):
        async with event_context(EventType.RESYNC):
            runtimes = [runtime(ENGINE)]
            await usage.enrich_with_usage(
                runtimes,
                include_request_metrics=True,
                include_token_usage=False,
                lookback_hours=24,
            )

    assert usage.EXTRA_USAGE_FIELD not in runtimes[0]
    assert runtimes[0]["name"].endswith(ENGINE)


@pytest.mark.asyncio
async def test_request_metrics_are_read_per_engine(usage: Any) -> None:
    counts = response(
        {
            "timeSeries": [
                {
                    "metric": {"labels": {"response_code_class": "2xx"}},
                    "resource": {"labels": {"reasoning_engine_id": ENGINE}},
                    "points": [{"value": {"int64Value": "5"}}],
                }
            ]
        }
    )
    latencies = response(
        {
            "timeSeries": [
                {
                    "metric": {},
                    "resource": {"labels": {"reasoning_engine_id": ENGINE}},
                    "points": [{"value": {"doubleValue": 9.8261648}}],
                }
            ]
        }
    )
    with (
        patch.object(
            usage.cloud_platform_token, "get", AsyncMock(return_value="token")
        ),
        patch.object(
            usage.http_async_client, "get", AsyncMock(side_effect=[counts, latencies])
        ),
    ):
        async with event_context(EventType.RESYNC):
            result = await usage.fetch_request_metrics(PROJECT_NUMBER, 24)

    assert result == {
        ENGINE: {
            "requestCount": 5,
            "failedRequestCount": 0,
            "requestLatencyMs": 9.83,
        }
    }


@pytest.mark.asyncio
async def test_the_latency_metric_is_aligned_as_a_distribution(usage: Any) -> None:
    """request_latencies is a DISTRIBUTION and ALIGN_MEAN is rejected on it with a 400,
    so the aligner has to differ from the one the counter uses."""
    empty = response({"timeSeries": []})
    get = AsyncMock(side_effect=[empty, empty])
    with (
        patch.object(
            usage.cloud_platform_token, "get", AsyncMock(return_value="token")
        ),
        patch.object(usage.http_async_client, "get", get),
    ):
        async with event_context(EventType.RESYNC):
            await usage.fetch_request_metrics(PROJECT_NUMBER, 24)

    count_call, latency_call = get.await_args_list
    assert count_call.kwargs["params"]["aggregation.perSeriesAligner"] == (
        usage.REQUEST_COUNT.aligner
    )
    assert latency_call.kwargs["params"]["aggregation.perSeriesAligner"] == (
        usage.REQUEST_LATENCY.aligner
    )
    assert usage.REQUEST_COUNT.aligner != usage.REQUEST_LATENCY.aligner


@pytest.mark.asyncio
async def test_tokens_are_attributed_by_the_engine_id_in_the_trace(usage: Any) -> None:
    """The trace names the engine by project id while the kind is listed by project
    number, so only the engine id itself is shared between them."""
    trace_page = response(
        {
            "traces": [
                {
                    "spans": [
                        {
                            "labels": {
                                "cloud.resource_id": f"//aiplatform.googleapis.com/projects/external-a2a-agents/locations/us-east1/reasoningEngines/{ENGINE}",
                                "gen_ai.usage.input_tokens": "120",
                                "gen_ai.usage.output_tokens": "45",
                                "gen_ai.request.model": "gemini-flash-latest",
                            }
                        },
                        {"labels": {"service.name": "no resource id here"}},
                    ]
                }
            ]
        }
    )
    with (
        patch.object(
            usage.cloud_platform_token, "get", AsyncMock(return_value="token")
        ),
        patch.object(
            usage.http_async_client, "get", AsyncMock(return_value=trace_page)
        ),
    ):
        async with event_context(EventType.RESYNC):
            result = await usage.fetch_token_usage(PROJECT_NUMBER, 24)

    assert result == {
        ENGINE: {
            "inputTokens": 120,
            "outputTokens": 45,
            "models": ["gemini-flash-latest"],
        }
    }


@pytest.mark.asyncio
async def test_trace_paging_stops_at_the_cap(usage: Any) -> None:
    """Trace volume follows how often the agents were called, which is unbounded, so the
    read is capped rather than followed to the end, and a capped read reports nothing: a
    partial sum would be synced as if it covered the whole lookback window."""
    endless = response(
        {
            "traces": [
                {
                    "spans": [
                        {
                            "labels": {
                                "cloud.resource_id": f"//aiplatform.googleapis.com/projects/p/locations/us-east1/reasoningEngines/{ENGINE}",
                                "gen_ai.usage.input_tokens": "10",
                            }
                        }
                    ]
                }
            ],
            "nextPageToken": "more",
        }
    )
    get = AsyncMock(return_value=endless)
    with (
        patch.object(
            usage.cloud_platform_token, "get", AsyncMock(return_value="token")
        ),
        patch.object(usage.http_async_client, "get", get),
    ):
        async with event_context(EventType.RESYNC):
            truncated = await usage.fetch_token_usage(PROJECT_NUMBER, 24)

    assert get.await_count == usage.MAX_TRACE_PAGES
    assert truncated == {}


def test_the_engine_id_is_taken_from_a_trace_resource_id(usage: Any) -> None:
    assert (
        usage._engine_id(
            f"//aiplatform.googleapis.com/projects/p/locations/us-east1/reasoningEngines/{ENGINE}"
        )
        == ENGINE
    )
    assert (
        usage._engine_id("//aiplatform.googleapis.com/projects/p/locations/l") is None
    )


@pytest.mark.asyncio
async def test_an_unparsable_token_label_leaves_the_runtime_synced(usage: Any) -> None:
    """The labels are strings an OTel exporter wrote. One that is not an integer must
    not take the inventory down with the enrichment."""
    trace_page = response(
        {
            "traces": [
                {
                    "spans": [
                        {
                            "labels": {
                                "cloud.resource_id": f"//aiplatform.googleapis.com/projects/p/locations/us-east1/reasoningEngines/{ENGINE}",
                                "gen_ai.usage.input_tokens": "",
                                "gen_ai.usage.output_tokens": "1.0",
                            }
                        }
                    ]
                }
            ]
        }
    )
    with (
        patch.object(
            usage.cloud_platform_token, "get", AsyncMock(return_value="token")
        ),
        patch.object(
            usage.http_async_client, "get", AsyncMock(return_value=trace_page)
        ),
    ):
        async with event_context(EventType.RESYNC):
            runtimes = [runtime(ENGINE)]
            await usage.enrich_with_usage(
                runtimes,
                include_request_metrics=False,
                include_token_usage=True,
                lookback_hours=24,
            )

    assert usage.EXTRA_USAGE_FIELD not in runtimes[0]
    assert runtimes[0]["name"].endswith(ENGINE)


@pytest.mark.asyncio
async def test_a_malformed_metric_point_leaves_the_runtime_synced(usage: Any) -> None:
    """Same contract on the Monitoring side: a series without the shape the parse
    expects nulls the properties rather than failing the kind."""
    malformed = response({"timeSeries": [{"points": [{"novalue": 1}]}]})
    with (
        patch.object(
            usage.cloud_platform_token, "get", AsyncMock(return_value="token")
        ),
        patch.object(usage.http_async_client, "get", AsyncMock(return_value=malformed)),
    ):
        async with event_context(EventType.RESYNC):
            runtimes = [runtime(ENGINE)]
            await usage.enrich_with_usage(
                runtimes,
                include_request_metrics=True,
                include_token_usage=False,
                lookback_hours=24,
            )

    assert usage.EXTRA_USAGE_FIELD not in runtimes[0]


@pytest.mark.asyncio
async def test_one_failed_lookup_keeps_the_other_one(usage: Any) -> None:
    """The two need permissions from different roles, so holding one and not the other
    is ordinary. Losing the metrics because the trace read failed would make the common
    case look like a total failure."""
    counts = response(
        {
            "timeSeries": [
                {
                    "metric": {"labels": {"response_code_class": "2xx"}},
                    "resource": {"labels": {"reasoning_engine_id": ENGINE}},
                    "points": [{"value": {"int64Value": "5"}}],
                }
            ]
        }
    )
    latencies = response({"timeSeries": []})
    denied = MagicMock(spec=httpx.Response)
    denied.raise_for_status.side_effect = httpx.HTTPStatusError(
        "403", request=MagicMock(), response=MagicMock()
    )
    with (
        patch.object(
            usage.cloud_platform_token, "get", AsyncMock(return_value="token")
        ),
        patch.object(
            usage.http_async_client,
            "get",
            AsyncMock(side_effect=[counts, latencies, denied]),
        ),
    ):
        async with event_context(EventType.RESYNC):
            runtimes = [runtime(ENGINE)]
            await usage.enrich_with_usage(
                runtimes,
                include_request_metrics=True,
                include_token_usage=True,
                lookback_hours=24,
            )

    assert runtimes[0][usage.EXTRA_USAGE_FIELD]["requestCount"] == 5
    assert "inputTokens" not in runtimes[0][usage.EXTRA_USAGE_FIELD]


@pytest.mark.asyncio
async def test_the_trace_read_asks_only_for_agent_traces(usage: Any) -> None:
    """Without the filter this reads the project's whole trace stream to find the few
    that carry an engine id, and the page cap then truncates the token totals."""
    get = AsyncMock(return_value=response({"traces": []}))
    with (
        patch.object(
            usage.cloud_platform_token, "get", AsyncMock(return_value="token")
        ),
        patch.object(usage.http_async_client, "get", get),
    ):
        async with event_context(EventType.RESYNC):
            await usage.fetch_token_usage(PROJECT_NUMBER, 24)

    assert get.await_args_list[0].kwargs["params"]["filter"] == (
        usage.AGENT_TRACE_FILTER
    )


@pytest.mark.asyncio
async def test_metrics_follow_every_page_of_series(usage: Any) -> None:
    """One series per engine, so a project with enough agents spills a page. Stopping at
    the first one syncs the rest with empty counts while the flag says it is on."""
    first = response(
        {
            "timeSeries": [
                {
                    "metric": {"labels": {"response_code_class": "2xx"}},
                    "resource": {"labels": {"reasoning_engine_id": "engine-a"}},
                    "points": [{"value": {"int64Value": "5"}}],
                }
            ],
            "nextPageToken": "more",
        }
    )
    second = response(
        {
            "timeSeries": [
                {
                    "metric": {"labels": {"response_code_class": "2xx"}},
                    "resource": {"labels": {"reasoning_engine_id": "engine-b"}},
                    "points": [{"value": {"int64Value": "7"}}],
                }
            ]
        }
    )
    empty = response({"timeSeries": []})
    with (
        patch.object(
            usage.cloud_platform_token, "get", AsyncMock(return_value="token")
        ),
        patch.object(
            usage.http_async_client,
            "get",
            AsyncMock(side_effect=[first, second, empty]),
        ),
    ):
        async with event_context(EventType.RESYNC):
            result = await usage.fetch_request_metrics(PROJECT_NUMBER, 24)

    assert result["engine-a"]["requestCount"] == 5
    assert result["engine-b"]["requestCount"] == 7


def count_series(response_class: str, count: int) -> dict[str, Any]:
    return {
        "metric": {"labels": {"response_code_class": response_class}},
        "resource": {"labels": {"reasoning_engine_id": ENGINE}},
        "points": [{"value": {"int64Value": str(count)}}],
    }


@pytest.mark.asyncio
async def test_failures_are_every_response_class_but_2xx(usage: Any) -> None:
    """The classes arrive as separate series for one engine, across pages."""
    first = response(
        {
            "timeSeries": [count_series("2xx", 41), count_series("4xx", 18)],
            "nextPageToken": "more",
        }
    )
    second = response({"timeSeries": [count_series("5xx", 9)]})
    latencies = response({"timeSeries": []})
    with (
        patch.object(
            usage.cloud_platform_token, "get", AsyncMock(return_value="token")
        ),
        patch.object(
            usage.http_async_client,
            "get",
            AsyncMock(side_effect=[first, second, latencies]),
        ),
    ):
        async with event_context(EventType.RESYNC):
            result = await usage.fetch_request_metrics(PROJECT_NUMBER, 24)

    assert result[ENGINE]["requestCount"] == 68
    assert result[ENGINE]["failedRequestCount"] == 27


@pytest.mark.asyncio
async def test_latency_is_not_split_by_response_class(usage: Any) -> None:
    """A mean per class cannot be recombined into the engine's mean."""
    get = AsyncMock(return_value=response({"timeSeries": []}))
    with (
        patch.object(
            usage.cloud_platform_token, "get", AsyncMock(return_value="token")
        ),
        patch.object(usage.http_async_client, "get", get),
    ):
        async with event_context(EventType.RESYNC):
            await usage.fetch_request_metrics(PROJECT_NUMBER, 24)

    count_groups, latency_groups = (
        call.kwargs["params"]["aggregation.groupByFields"]
        for call in get.await_args_list
    )
    assert count_groups == [
        "resource.labels.reasoning_engine_id",
        "metric.labels.response_code_class",
    ]
    assert latency_groups == ["resource.labels.reasoning_engine_id"]


@pytest.mark.asyncio
@pytest.mark.parametrize("failing", ["request_count", "request_latencies"])
async def test_one_failed_metric_keeps_the_other_and_invents_no_zero(
    usage: Any, failing: str
) -> None:
    """A property that was not read stays empty: a zero would read as no traffic."""
    latency = {
        "metric": {},
        "resource": {"labels": {"reasoning_engine_id": ENGINE}},
        "points": [{"value": {"doubleValue": 9.83}}],
    }
    refused = MagicMock(spec=httpx.Response)
    refused.raise_for_status.side_effect = httpx.HTTPStatusError(
        "400", request=MagicMock(), response=MagicMock()
    )

    async def get(url: str, params: dict[str, Any], **kwargs: Any) -> MagicMock:
        if failing in params["filter"]:
            return refused
        if "request_count" in params["filter"]:
            return response({"timeSeries": [count_series("2xx", 5)]})
        return response({"timeSeries": [latency]})

    with (
        patch.object(
            usage.cloud_platform_token, "get", AsyncMock(return_value="token")
        ),
        patch.object(usage.http_async_client, "get", get),
    ):
        async with event_context(EventType.RESYNC):
            runtimes = [runtime(ENGINE)]
            await usage.enrich_with_usage(
                runtimes,
                include_request_metrics=True,
                include_token_usage=False,
                lookback_hours=24,
            )

    assert runtimes[0][usage.EXTRA_USAGE_FIELD] == (
        {"requestLatencyMs": 9.83}
        if failing == "request_count"
        else {"requestCount": 5, "failedRequestCount": 0}
    )


@pytest.mark.asyncio
async def test_a_refused_trace_read_is_not_repeated_for_every_batch(usage: Any) -> None:
    refused = MagicMock(spec=httpx.Response)
    refused.raise_for_status.side_effect = httpx.HTTPStatusError(
        "403", request=MagicMock(), response=MagicMock()
    )
    get = AsyncMock(return_value=refused)
    with (
        patch.object(
            usage.cloud_platform_token, "get", AsyncMock(return_value="token")
        ),
        patch.object(usage.http_async_client, "get", get),
    ):
        async with event_context(EventType.RESYNC):
            for _ in range(2):
                await usage.enrich_with_usage(
                    [runtime(ENGINE)],
                    include_request_metrics=False,
                    include_token_usage=True,
                    lookback_hours=24,
                )

    assert get.await_count == 1
