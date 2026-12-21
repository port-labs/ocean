import json
from datetime import UTC, date, datetime
from pathlib import Path
from traceback import format_exception
from typing import Any, cast
from unittest.mock import Mock

import jq  # type: ignore[import-not-found]
import pytest
import yaml  # type: ignore[import-untyped]
from pydantic.v1 import ValidationError

from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.config.port_app_config import LitellmPortAppConfig
from litellm.config.resources import LitellmModelCostResourceConfig
from litellm.config.selectors import DEFAULT_LOOKBACK_DAYS
from litellm.core.exporters.model_cost.exporter import (
    DAILY_ACTIVITY_ENDPOINT,
    ModelCostExporter,
    date_range,
)
from litellm.core.exporters.model_cost.options import ListModelCostOptions
from litellm.core.registry import resolve_spec
from litellm.helpers.exceptions import LitellmResponseError
from litellm.kinds import ObjectKind

PORT_DIR = Path(__file__).parents[4] / ".port"
PORT_APP_CONFIG = PORT_DIR / "resources/port-app-config.yml"


@pytest.fixture(autouse=True)
def fixed_utc_day(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Mock(wraps=datetime)
    clock.now.return_value = datetime(2026, 12, 21, 23, 30, tzinfo=UTC)
    monkeypatch.setattr("litellm.core.exporters.model_cost.exporter.datetime", clock)


class _Proxy:
    def __init__(self, payload: Any) -> None:
        self.payload = payload
        self.calls: list[tuple[str, dict[str, Any] | None]] = []

    async def send_api_request(
        self, endpoint: str, params: dict[str, Any] | None = None
    ) -> Any:
        self.calls.append((endpoint, params))
        return self.payload


def _metrics(spend: float, requests: int) -> dict[str, Any]:
    return {
        "spend": spend,
        "prompt_tokens": 10 * requests,
        "completion_tokens": 5 * requests,
        "total_tokens": 15 * requests,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 0,
        "api_requests": requests,
        "successful_requests": requests,
        "failed_requests": 0,
        "guardrail_spend": spend / 10,
    }


async def _collect(
    proxy: _Proxy, options: ListModelCostOptions | None = None
) -> list[list[dict[str, Any]]]:
    exporter = ModelCostExporter(cast(LiteLLMClient, proxy))
    return [
        batch
        async for batch in exporter.get_resources(options or ListModelCostOptions())
    ]


def test_date_range_counts_today_in_utc() -> None:
    today = datetime(2026, 12, 21, 23, 30, tzinfo=UTC)

    assert date_range(1, today) == (date(2026, 12, 21), date(2026, 12, 21))
    assert date_range(30, today) == (date(2026, 11, 22), date(2026, 12, 21))


async def test_one_record_per_day_and_model_group() -> None:
    proxy = _Proxy(
        {
            "results": [
                {
                    "date": "2026-12-21",
                    "metrics": _metrics(0.5, 9),
                    "breakdown": {
                        "model_groups": {
                            "gpt-4.1-mini": {
                                "metrics": _metrics(0.25, 4),
                                "metadata": {},
                                "api_key_breakdown": {
                                    "hashed-key": {"metadata": {"key_alias": "ci"}}
                                },
                            },
                            "claude-sonnet": {"metrics": _metrics(0.25, 5)},
                        },
                        "api_keys": {"hashed-key": {"metrics": _metrics(0.5, 9)}},
                    },
                },
                {"date": "2026-12-20", "metrics": _metrics(0, 0), "breakdown": {}},
            ],
            "metadata": {"total_spend": 0.5},
        }
    )

    batches = await _collect(proxy, ListModelCostOptions(lookback_days=7))

    assert proxy.calls == [
        (
            DAILY_ACTIVITY_ENDPOINT,
            {
                "start_date": "2026-12-15",
                "end_date": "2026-12-21",
                "include_entity_breakdown": False,
                "api_key_limit": 1,
            },
        )
    ]
    assert batches == [
        [
            {
                "date": "2026-12-21",
                "model_group": "gpt-4.1-mini",
                **{
                    k: v for k, v in _metrics(0.25, 4).items() if k != "guardrail_spend"
                },
            },
            {
                "date": "2026-12-21",
                "model_group": "claude-sonnet",
                **{
                    k: v for k, v in _metrics(0.25, 5).items() if k != "guardrail_spend"
                },
            },
        ]
    ]


async def test_missing_metrics_count_as_zero() -> None:
    proxy = _Proxy(
        {
            "results": [
                {
                    "date": "2026-12-21",
                    "breakdown": {"model_groups": {"m": {"metrics": {"spend": 2}}}},
                }
            ]
        }
    )

    [[record]] = await _collect(proxy)

    assert record["spend"] == 2.0
    assert record["api_requests"] == 0
    assert record["total_tokens"] == 0


async def test_no_activity_yields_nothing() -> None:
    assert await _collect(_Proxy({"results": []})) == []


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"data": []},
        {"results": [{"breakdown": {}}]},
        {"results": [{"date": "2026-12-21", "breakdown": {"model_groups": []}}]},
        {"results": [{"date": "2026-12-21T05:00:00Z"}]},
        {"results": [{"date": "2026-13-45"}]},
        {"results": [], "metadata": {"has_more": True}},
        # Requests but no model groups: yielding nothing would delete the day.
        {"results": [{"date": "2026-12-21", "metrics": {"api_requests": 1}}]},
    ],
)
async def test_unexpected_response_stops_the_sync(payload: Any) -> None:
    with pytest.raises(LitellmResponseError, match=DAILY_ACTIVITY_ENDPOINT):
        await _collect(_Proxy(payload))


@pytest.mark.parametrize(
    "metric",
    [
        {"spend": float("nan")},
        {"spend": float("inf")},
        {"spend": -0.5},
        {"prompt_tokens": -1},
        {"spend": "private-key-alias"},
    ],
)
async def test_invalid_metrics_fail_without_exposing_payload(
    metric: dict[str, Any],
) -> None:
    groups = {"m": {"metrics": metric}}
    proxy = _Proxy(
        {"results": [{"date": "2026-12-21", "breakdown": {"model_groups": groups}}]}
    )
    with pytest.raises(LitellmResponseError, match=DAILY_ACTIVITY_ENDPOINT) as exc:
        await _collect(proxy)
    assert "private-key-alias" not in "".join(format_exception(exc.value))


def _model_cost_config(selector: dict[str, Any]) -> LitellmModelCostResourceConfig:
    return LitellmModelCostResourceConfig.parse_obj(
        {
            "kind": "model-cost",
            "selector": {"query": "true", **selector},
            "port": {
                "entity": {
                    "mappings": {
                        "identifier": ".model_group",
                        "blueprint": '"litellmModelCost"',
                    }
                }
            },
        }
    )


@pytest.mark.parametrize("days", [1, 90, 400])
def test_selector_accepts_days_in_range(days: int) -> None:
    config = _model_cost_config({"lookbackDays": days})
    spec = resolve_spec(ObjectKind.MODEL_COST)
    assert spec is not None
    assert spec.build_options(config) == ListModelCostOptions(lookback_days=days)


@pytest.mark.parametrize("days", [0, 401])
def test_selector_rejects_days_out_of_range(days: int) -> None:
    with pytest.raises(ValidationError, match="lookbackDays"):
        _model_cost_config({"lookbackDays": days})


def test_default_mapping_parses_with_the_default_window() -> None:
    raw = yaml.safe_load(PORT_APP_CONFIG.read_text())
    config = LitellmPortAppConfig.parse_obj(raw)
    [resource] = [r for r in config.resources if r.kind == ObjectKind.MODEL_COST]

    assert isinstance(resource, LitellmModelCostResourceConfig)
    assert resource.selector.lookback_days == DEFAULT_LOOKBACK_DAYS


async def test_agent_mcp_and_placeholder_buckets_are_dropped() -> None:
    groups = {
        name: {"metrics": {"spend": 1, "api_requests": 1}}
        for name in (
            "gpt-4.1-mini",
            "a2a_agent/Support Resolver",
            "MCP: list_blueprints",
            "unknown-model",
            "unknown-model-group",
            "",
        )
    }
    proxy = _Proxy(
        {"results": [{"date": "2026-12-21", "breakdown": {"model_groups": groups}}]}
    )

    [[record]] = await _collect(proxy)

    assert record["model_group"] == "gpt-4.1-mini"


async def test_agents_called_as_models_are_dropped() -> None:
    groups = {
        name: {"metrics": {"spend": 1}} for name in ("gpt-4.1-mini", "a2a/helpdesk")
    }
    proxy = _Proxy(
        {"results": [{"date": "2026-12-21", "breakdown": {"model_groups": groups}}]}
    )

    [[record]] = await _collect(proxy)

    assert record["model_group"] == "gpt-4.1-mini"


async def test_default_mapping_reads_the_exported_record() -> None:
    raw = yaml.safe_load(PORT_APP_CONFIG.read_text())
    config = LitellmPortAppConfig.parse_obj(raw)
    [resource] = [r for r in config.resources if r.kind == ObjectKind.MODEL_COST]
    mappings = resource.port.entity.mappings
    example = json.loads((PORT_DIR / "examples/model-cost/a.json").read_text())
    metrics = {k: v for k, v in example.items() if k not in ("date", "model_group")}
    groups = {"gpt-4.1-mini": {"metrics": metrics}}
    day = {
        "date": "2026-12-21",
        "metrics": metrics,
        "breakdown": {"model_groups": groups},
    }
    [[record]] = await _collect(_Proxy({"results": [day]}))
    assert record == example

    def run(expression: object) -> Any:
        assert isinstance(expression, str)
        return jq.compile(expression).input_value(record).first()

    assert run(resource.selector.query) is True
    assert run(mappings.identifier) == "2026-12-21@gpt-4.1-mini"
    spaced = {**record, "model_group": "GPT 4 (eu)"}
    identifier = jq.compile(cast(str, mappings.identifier)).input_value(spaced).first()
    assert identifier == "2026-12-21@GPT-4--eu-"
    assert run(mappings.title) == "gpt-4.1-mini 2026-12-21"
    blueprints = json.loads((PORT_DIR / "resources/blueprints.json").read_text())
    [blueprint] = [b for b in blueprints if b["identifier"] == run(mappings.blueprint)]
    assert mappings.properties.keys() == blueprint["schema"]["properties"].keys()
    assert {k: run(v) for k, v in mappings.properties.items()} == {
        "date": "2026-12-21T00:00:00Z",
        "modelGroup": "gpt-4.1-mini",
        "spend": 0.25,
        "promptTokens": 50000,
        "completionTokens": 12000,
        "totalTokens": 62000,
        "cacheReadInputTokens": 1000,
        "cacheCreationInputTokens": 500,
        "apiRequests": 101,
        "successfulRequests": 99,
        "failedRequests": 2,
    }


async def test_each_day_is_its_own_batch() -> None:
    proxy = _Proxy(
        {
            "results": [
                {
                    "date": "2026-12-21",
                    "breakdown": {"model_groups": {"m": {"metrics": {"spend": 1}}}},
                },
                {
                    "date": "2026-12-20",
                    "breakdown": {"model_groups": {"m": {"metrics": {"spend": 2}}}},
                },
            ]
        }
    )

    batches = await _collect(proxy)

    assert [[(r["date"], r["spend"]) for r in batch] for batch in batches] == [
        [("2026-12-21", 1.0)],
        [("2026-12-20", 2.0)],
    ]


async def test_one_day_with_requests_but_no_model_groups_stops_the_sync() -> None:
    # Another day having model groups must not hide it: that day's entities
    # would be deleted.
    proxy = _Proxy(
        {
            "results": [
                {
                    "date": "2026-12-21",
                    "metrics": {"api_requests": 3},
                    "breakdown": {"model_groups": {"m": {"metrics": {"spend": 1}}}},
                },
                {"date": "2026-12-20", "metrics": {"api_requests": 2}},
            ]
        }
    )

    with pytest.raises(LitellmResponseError, match="2026-12-20"):
        await _collect(proxy)
