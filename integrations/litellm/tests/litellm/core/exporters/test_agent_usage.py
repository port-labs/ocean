from pathlib import Path
from typing import Any, cast
from unittest.mock import MagicMock, patch

import jq  # type: ignore[import-not-found]
import pytest
import yaml  # type: ignore[import-untyped]

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.config.port_app_config import LitellmPortAppConfig
from litellm.config.resources import LitellmAgentUsageResourceConfig
from litellm.core.exporters.agent.exporter import AGENTS_ENDPOINT
from litellm.core.exporters.agent_usage.exporter import (
    AGENT_ACTIVITY_ENDPOINT,
    AgentUsageExporter,
)
from litellm.core.exporters.agent_usage.options import (
    AgentFilter,
    ListAgentUsageOptions,
)
from litellm.core.exporters.model_cost.exporter import date_range
from litellm.core.registry import resolve_spec
from litellm.helpers.exceptions import LitellmResponseError, MissingScopeError
from litellm.kinds import ObjectKind

PORT_APP_CONFIG = Path(__file__).parents[4] / ".port/resources/port-app-config.yml"


class _Proxy:
    def __init__(
        self, payload: Any, agents: list[RAW_ITEM] | Exception | None = None
    ) -> None:
        self.payload = payload
        self.agents = agents if agents is not None else []
        self.calls: list[str] = []
        self.params: dict[str, Any] | None = None

    async def send_api_request(
        self, endpoint: str, params: dict[str, Any] | None = None
    ) -> Any:
        self.calls.append(endpoint)
        self.params = params
        return self.payload

    async def send_list_request(self, endpoint: str) -> list[RAW_ITEM]:
        self.calls.append(endpoint)
        if isinstance(self.agents, Exception):
            raise self.agents
        return self.agents


def _usage(entities: dict[str, Any]) -> dict[str, Any]:
    return {"results": [{"date": "2026-12-21", "breakdown": {"entities": entities}}]}


def _entity(name: str | None, requests: int = 1) -> dict[str, Any]:
    return {
        "metrics": {"spend": 0.0, "total_tokens": 7, "api_requests": requests},
        "metadata": {"agent_name": name} if name else {},
        "api_key_breakdown": {"hashed-key": {"metadata": {"key_alias": "ci"}}},
    }


AGENTS: list[RAW_ITEM] = [
    {"agent_id": "agent-1", "agent_name": "helpdesk"},
    {"agent_id": "config-agent", "agent_name": "from-config"},
    {"agent_id": "off", "agent_name": "retired", "enabled": False},
    {"agent_name": "no id"},
]


async def _collect(
    proxy: _Proxy, options: ListAgentUsageOptions | None = None
) -> list[dict[str, Any]]:
    exporter = AgentUsageExporter(cast(LiteLLMClient, proxy))
    # One batch per day; the records of every day, in order.
    return [
        record
        async for batch in exporter.get_resources(options or ListAgentUsageOptions())
        for record in batch
    ]


def _relations(records: list[dict[str, Any]]) -> dict[str, bool]:
    return {r["agent_id"]: r["agent_in_catalog"] for r in records}


async def test_rows_relate_only_to_agents_on_the_proxy() -> None:
    proxy = _Proxy(
        _usage(
            {
                "agent-1": _entity("helpdesk", 3),
                "config-agent": _entity(None),
                "no-such-agent": _entity(None),
            }
        ),
        agents=AGENTS,
    )

    records = await _collect(proxy)

    assert proxy.calls == [AGENT_ACTIVITY_ENDPOINT, AGENTS_ENDPOINT]
    start, end = date_range(30)
    assert proxy.params == {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "include_entity_breakdown": True,
        "api_key_limit": 1,
    }
    assert [(r["agent_id"], r["agent_name"]) for r in records] == [
        ("agent-1", "helpdesk"),
        ("config-agent", "from-config"),
        ("no-such-agent", None),
    ]
    assert _relations(records) == {
        "agent-1": True,
        "config-agent": True,
        "no-such-agent": False,
    }
    assert records[0]["api_requests"] == 3


async def test_disabled_and_unsynced_agents_get_no_relation() -> None:
    usage = _usage({"agent-1": _entity("helpdesk"), "off": _entity("retired")})

    default = await _collect(_Proxy(usage, AGENTS))
    enabled_only = await _collect(
        _Proxy(usage, AGENTS),
        ListAgentUsageOptions(agent_filters=[AgentFilter(include_disabled=False)]),
    )
    no_agent_kind = await _collect(
        _Proxy(usage, AGENTS), ListAgentUsageOptions(agent_filters=[])
    )

    assert _relations(default) == {"agent-1": True, "off": True}
    assert _relations(enabled_only) == {"agent-1": True, "off": False}
    assert _relations(no_agent_kind) == {"agent-1": False, "off": False}


async def test_agents_the_agent_query_leaves_out_get_no_relation() -> None:
    usage = _usage({"agent-1": _entity("helpdesk"), "off": _entity("retired")})

    async def relations(*queries: str) -> dict[str, bool]:
        filters = [AgentFilter(query=query) for query in queries]
        options = ListAgentUsageOptions(agent_filters=filters)
        return _relations(await _collect(_Proxy(usage, AGENTS), options))

    assert await relations('.agent_name == "helpdesk"') == {
        "agent-1": True,
        "off": False,
    }
    # Any agent resource that keeps the agent is enough.
    assert await relations('.agent_name == "helpdesk"', '.agent_name == "retired"') == {
        "agent-1": True,
        "off": True,
    }
    # As in Ocean, only `true` keeps an agent; other results and errors do not.
    assert await relations(".agent_name") == {"agent-1": False, "off": False}
    assert await relations(".agent_name | error") == {"agent-1": False, "off": False}
    assert await relations("not ( valid") == {"agent-1": False, "off": False}


async def test_no_usage_skips_the_agent_listing() -> None:
    proxy = _Proxy(_usage({}))

    assert await _collect(proxy) == []
    assert proxy.calls == [AGENT_ACTIVITY_ENDPOINT]


async def test_rows_get_no_relation_when_agents_cannot_be_listed() -> None:
    proxy = _Proxy(
        _usage({"agent-1": _entity("helpdesk")}),
        agents=MissingScopeError(AGENTS_ENDPOINT),
    )

    [record] = await _collect(proxy)

    assert record["agent_in_catalog"] is False


async def test_other_agent_listing_failures_stop_the_sync() -> None:
    proxy = _Proxy(
        _usage({"agent-1": _entity("helpdesk")}),
        agents=LitellmResponseError("bad page"),
    )

    with pytest.raises(LitellmResponseError, match="bad page"):
        await _collect(proxy)


@pytest.mark.parametrize(
    "payload",
    [
        {"data": []},
        {"results": [{"breakdown": {"entities": {}}}]},
        {"results": [{"date": "2026-12-21", "breakdown": {"entities": []}}]},
        {"results": [], "metadata": {"has_more": True}},
        # Requests but no agents: yielding nothing would delete the day.
        {"results": [{"date": "2026-12-21", "metrics": {"api_requests": 1}}]},
        # Another day with agents must not hide a day without them.
        {
            "results": [
                {
                    "date": "2026-12-21",
                    "breakdown": {"entities": {"a": {"metrics": {"spend": 1}}}},
                },
                {"date": "2026-12-20", "metrics": {"api_requests": 2}},
            ]
        },
        {"results": [{"date": "2026-13-45"}]},
    ],
)
async def test_unexpected_response_stops_the_sync(payload: Any) -> None:
    with pytest.raises(LitellmResponseError, match=AGENT_ACTIVITY_ENDPOINT):
        await _collect(_Proxy(payload))


def _default_resources() -> LitellmPortAppConfig:
    return LitellmPortAppConfig.parse_obj(yaml.safe_load(PORT_APP_CONFIG.read_text()))


def test_default_mapping_relates_only_synced_agents() -> None:
    [resource] = [
        r for r in _default_resources().resources if r.kind == ObjectKind.AGENT_USAGE
    ]
    assert isinstance(resource, LitellmAgentUsageResourceConfig)
    mappings = resource.port.entity.mappings

    def run(expression: object, record: dict[str, Any]) -> Any:
        assert isinstance(expression, str)
        return jq.compile(expression).input_value(record).first()

    known = {"date": "2026-12-21", "agent_id": "agent-1", "agent_name": "helpdesk"}
    unknown = {
        "date": "2026-12-21",
        "agent_id": "no such/agent!",
        "agent_name": None,
    }
    relation = mappings.relations["agent"]
    assert run(relation, {**known, "agent_in_catalog": True}) == "agent-1"
    assert run(relation, {**unknown, "agent_in_catalog": False}) is None
    assert run(mappings.identifier, unknown) == "2026-12-21@no-such/agent-"
    assert run(mappings.title, unknown) == "no such/agent! 2026-12-21"
    assert run(mappings.properties["date"], known) == "2026-12-21T00:00:00Z"


def test_options_follow_the_agent_kind_of_the_resync() -> None:
    config = _default_resources()
    [usage] = [r for r in config.resources if r.kind == ObjectKind.AGENT_USAGE]
    spec = resolve_spec(ObjectKind.AGENT_USAGE)
    assert spec is not None
    kinds = [r.kind for r in config.resources]
    assert kinds.index(ObjectKind.AGENT) < kinds.index(ObjectKind.AGENT_USAGE)

    # Outside a resync there is no mapping to read, so every listed agent relates.
    assert spec.build_options(usage) == ListAgentUsageOptions(lookback_days=30)

    def options() -> ListAgentUsageOptions:
        built = spec.build_options(usage)
        assert isinstance(built, ListAgentUsageOptions)
        return built

    event = MagicMock()
    with patch("litellm.core.registry.event", new=event):
        event.port_app_config = config
        assert options().agent_filters == [AgentFilter()]

        for agent in config.resources:
            if agent.kind == ObjectKind.AGENT:
                agent.selector.include_disabled = False
                agent.selector.query = '.agent_name != "retired"'
        assert options().agent_filters == [
            AgentFilter(query='.agent_name != "retired"', include_disabled=False)
        ]

        event.port_app_config = LitellmPortAppConfig(resources=[usage])
        assert options().agent_filters == []


async def test_selector_queries_compile_once_per_resync() -> None:
    days = [
        {"date": day, "breakdown": {"entities": {"agent-1": _entity("helpdesk")}}}
        for day in ("2026-12-21", "2026-12-20", "2026-12-19")
    ]
    options = ListAgentUsageOptions(
        agent_filters=[AgentFilter(query="true"), AgentFilter(query=".enabled")]
    )

    with patch(
        "litellm.core.exporters.agent_usage.exporter.jq.compile", wraps=jq.compile
    ) as compile_query:
        records = await _collect(_Proxy({"results": days}, AGENTS), options)

    assert len(records) == 3
    assert all(r["agent_in_catalog"] for r in records)
    # Once per agent resource, whatever the number of agents and days.
    assert compile_query.call_count == 2
