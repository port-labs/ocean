import asyncio
import json
import re
from pathlib import Path
from typing import Any, cast
from unittest.mock import MagicMock, patch

import jq  # type: ignore[import-not-found]
import pytest
import yaml  # type: ignore[import-untyped]
from loguru import logger

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.config.port_app_config import LitellmPortAppConfig
from litellm.config.resources import LitellmSessionResourceConfig
from litellm.core.exporters.agent_usage.exporter import AGENT_ACTIVITY_ENDPOINT
from litellm.core.exporters.agent_usage.options import AgentFilter
from litellm.core.exporters.model_cost.exporter import (
    DAILY_ACTIVITY_ENDPOINT,
    date_range,
)
from litellm.core.exporters.session.exporter import (
    MAX_CONCURRENT_TEXT_READS,
    MAX_SESSION_TEXT_BYTES,
    MAX_TEXT_CHARACTERS,
    SPEND_LOG_TEXT_ENDPOINT,
    SPEND_LOGS_ENDPOINT,
    SPEND_LOGS_PAGE_SIZE,
    SessionExporter,
)
from litellm.core.exporters.session.options import ListSessionOptions
from litellm.core.registry import resolve_spec
from litellm.helpers.exceptions import LitellmResponseError, MissingScopeError
from litellm.kinds import ObjectKind

PORT_DIR = Path(__file__).parents[4] / ".port"

AGENTS: list[RAW_ITEM] = [
    {"agent_id": "agent-1", "agent_name": "helpdesk"},
    {"agent_id": "agent-2", "agent_name": "billing"},
    {"agent_id": "off", "agent_name": "retired", "enabled": False},
]


def _log(request_id: str, session_id: str | None = "s1", **fields: Any) -> RAW_ITEM:
    return {
        "request_id": request_id,
        "session_id": session_id,
        "agent_id": "agent-1",
        "model": "a2a_agent/helpdesk",
        "model_group": "a2a_agent/helpdesk",
        "status": "success",
        "startTime": "2026-12-31T08:00:00Z",
        "endTime": "2026-12-31T08:00:01Z",
        "spend": 0.5,
        "prompt_tokens": 2,
        "completion_tokens": 3,
        **fields,
    }


def _text(prompt: object, reply: str = "a reply") -> RAW_ITEM:
    return {
        "proxy_server_request": {"params": {"message": prompt}},
        "response": {"result": {"parts": [{"kind": "text", "text": reply}]}},
    }


def _message(text: str) -> RAW_ITEM:
    return {"parts": [{"kind": "text", "text": text}]}


class _Proxy:
    """Serves spend logs newest first, filtered by model, as the proxy does."""

    def __init__(
        self,
        logs: list[RAW_ITEM],
        texts: dict[str, Any] | None = None,
        agents: list[RAW_ITEM] | Exception = AGENTS,
        failing_page: int | None = None,
        usage_models: set[str] | None = None,
        usage_model_groups: set[str] | None = None,
        has_admin_view: bool = True,
    ) -> None:
        self.has_admin_view = has_admin_view
        self.logs = sorted(logs, key=lambda log: log["startTime"], reverse=True)
        self.texts = texts or {}
        self.agents = agents
        self.failing_page = failing_page
        self.usage_models = (
            {log["model"] for log in logs} if usage_models is None else usage_models
        )
        self.usage_model_groups = usage_model_groups or {
            log["model_group"] for log in logs if log["model_group"]
        }
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.reading = 0
        self.most_reading = 0

    async def send_api_request(self, endpoint: str, params: dict[str, Any]) -> Any:
        self.calls.append((endpoint, params))
        if endpoint == DAILY_ACTIVITY_ENDPOINT:
            assert params["user_id"]
            if not self.has_admin_view:
                raise MissingScopeError(endpoint)
            return {"results": []}
        if endpoint == AGENT_ACTIVITY_ENDPOINT:
            breakdown: dict[str, Any] = {
                "models": {model: {} for model in self.usage_models},
                "model_groups": {group: {} for group in self.usage_model_groups},
            }
            metrics = {"api_requests": len(self.logs)}
            day = {"date": "2026-12-31", "metrics": metrics, "breakdown": breakdown}
            # Every real day with requests has an entry per agent.
            breakdown["entities"] = {
                log["agent_id"]: {"metrics": {}} for log in self.logs
            }
            return {"results": [day]}
        if endpoint == SPEND_LOGS_ENDPOINT:
            page = params["page"]
            if page == self.failing_page:
                return {}
            matching = [log for log in self.logs if log["model"] == params["model"]]
            start = (page - 1) * params["page_size"]
            return {"data": matching[start : start + params["page_size"]]}
        assert endpoint == SPEND_LOG_TEXT_ENDPOINT
        self.reading += 1
        self.most_reading = max(self.most_reading, self.reading)
        await asyncio.sleep(0)
        self.reading -= 1
        text = self.texts.get(params["request_id"], [])
        return [text] if isinstance(text, dict) else text

    async def send_list_request(self, endpoint: str) -> list[RAW_ITEM]:
        if isinstance(self.agents, Exception):
            raise self.agents
        return self.agents

    def params_of(self, endpoint: str) -> list[dict[str, Any]]:
        return [params for called, params in self.calls if called == endpoint]


async def _collect(
    proxy: _Proxy, include_content: bool = False, **options: Any
) -> dict[str, dict[str, Any]]:
    exporter = SessionExporter(cast(LiteLLMClient, proxy))
    listed = ListSessionOptions(include_content=include_content, **options)
    return {
        record["session_id"]: record
        async for batch in exporter.get_resources(listed)
        for record in batch
    }


@pytest.fixture
def warnings() -> Any:
    messages: list[str] = []
    sink = logger.add(lambda message: messages.append(message), level="WARNING")
    yield messages
    logger.remove(sink)


async def test_requests_are_grouped_by_session() -> None:
    proxy = _Proxy(
        [
            _log("r1", startTime="2026-12-31T08:00:00Z", agent_id="agent-2"),
            _log(
                "r2",
                startTime="2026-12-31T09:00:00Z",
                endTime="2026-12-31T09:00:05Z",
                status="failure",
            ),
            _log("r3", session_id=None),
        ]
    )

    sessions = await _collect(proxy)

    assert sessions["s1"] == {
        "session_id": "s1",
        "agent_ids": ["agent-2", "agent-1"],
        "status": "failure",
        "started_at": "2026-12-31T08:00:00+00:00",
        "updated_at": "2026-12-31T09:00:05+00:00",
        "request_count": 2,
        "failed_request_count": 1,
        "prompt_tokens": 4,
        "completion_tokens": 6,
        "spend": 1.0,
    }
    # The proxy can be set to leave out missing session ids.
    assert sessions.keys() == {"s1", "r3"}


async def test_requests_that_start_together_keep_the_same_status() -> None:
    logs = [_log("r1", status="failure"), _log("r2", status="success")]

    first = await _collect(_Proxy(logs))
    second = await _collect(_Proxy(logs[::-1]))

    assert first == second


async def test_today_is_included() -> None:
    proxy = _Proxy([_log("r1")])

    await _collect(proxy, lookback_days=7)

    start, end = date_range(7)
    assert proxy.params_of(SPEND_LOGS_ENDPOINT) == [
        {
            "model": "a2a_agent/helpdesk",
            "start_date": start.isoformat(),
            "end_date": f"{end.isoformat()} 23:59:59",
            "page": 1,
            "page_size": SPEND_LOGS_PAGE_SIZE,
        }
    ]


async def test_sessions_survive_an_agent_rename_on_the_same_day() -> None:
    logs = [
        _log("r1", "before", model_group="a2a_agent/old name"),
        _log("r2", "after", model_group="a2a_agent/new name"),
    ]
    # Usage keeps the day's first name, and the agent list has only the last one.
    proxy = _Proxy(logs, usage_model_groups={"a2a_agent/old name"})

    assert (await _collect(proxy)).keys() == {"before", "after"}


async def test_model_calls_and_rejected_agent_calls_are_left_out() -> None:
    proxy = _Proxy(
        [
            _log("r1", "agent"),
            _log("r2", "model", model="gpt-4.1", model_group="gpt-4.1"),
            _log("r3", "typo", model="a2a_agent/typo", model_group=None),
        ]
    )

    assert (await _collect(proxy)).keys() == {"agent"}
    read = {params["model"] for params in proxy.params_of(SPEND_LOGS_ENDPOINT)}
    assert read == {"a2a_agent/helpdesk", "a2a_agent/typo"}


async def test_sessions_relate_only_to_agents_the_agent_kind_syncs() -> None:
    logs = [
        _log("r1", agent_id="agent-1"),
        _log("r2", agent_id="off"),
        _log("r3", agent_id="deleted"),
    ]
    filters = [AgentFilter(query="true", include_disabled=False)]

    sessions = await _collect(_Proxy(logs), agent_filters=filters)

    assert sessions["s1"]["agent_ids"] == ["agent-1"]


async def test_sessions_sync_when_the_key_cannot_list_agents(
    warnings: list[str],
) -> None:
    proxy = _Proxy([_log("r1")], agents=MissingScopeError("v1/agents"))

    sessions = await _collect(proxy)

    assert sessions["s1"]["agent_ids"] == []
    assert "the key cannot list agents" in warnings[0]


async def test_every_page_is_read() -> None:
    logs = [_log(f"r{number}") for number in range(SPEND_LOGS_PAGE_SIZE + 1)]

    sessions = await _collect(_Proxy(logs))

    assert sessions["s1"]["request_count"] == SPEND_LOGS_PAGE_SIZE + 1


async def test_an_unreadable_page_stops_the_sync() -> None:
    logs = [_log(f"r{number}") for number in range(SPEND_LOGS_PAGE_SIZE + 1)]

    with pytest.raises(LitellmResponseError, match="spend/logs/v2 at data"):
        await _collect(_Proxy(logs, failing_page=2))


async def test_a_key_without_admin_view_stops_the_sync() -> None:
    proxy = _Proxy([_log("r1")], has_admin_view=False)

    with pytest.raises(MissingScopeError):
        await _collect(proxy)

    assert [endpoint for endpoint, _ in proxy.calls] == [DAILY_ACTIVITY_ENDPOINT]


async def test_usage_without_models_stops_the_sync() -> None:
    with pytest.raises(LitellmResponseError, match="2026-12-31 .* but no models"):
        await _collect(_Proxy([_log("r1")], usage_models=set()))


async def test_text_is_read_only_when_asked_for() -> None:
    texts = {"r1": _text(_message("hello"), "hi")}
    proxy = _Proxy([_log("r1")], texts)

    assert "messages" not in (await _collect(proxy))["s1"]
    assert proxy.params_of(SPEND_LOG_TEXT_ENDPOINT) == []

    sessions = await _collect(proxy, include_content=True)

    assert sessions["s1"]["messages"] == [
        {
            "sent_at": "2026-12-31T08:00:00Z",
            "prompt": "hello",
            "reply": "hi",
            "state": "completed",
        }
    ]


@pytest.mark.parametrize(
    ("stored", "reply", "state"),
    [
        # A streamed call keeps only its last event, which has no text.
        ({"result": {"status": {"state": "completed"}}}, None, "completed"),
        ({"result": {"status": {"state": "working"}}}, None, "working"),
        # A failed call, or text storage turned off.
        ({}, None, None),
    ],
)
async def test_missing_replies_are_empty(
    stored: dict[str, Any], reply: str | None, state: str | None
) -> None:
    texts = {"r1": {"proxy_server_request": {}, "response": stored}}

    sessions = await _collect(_Proxy([_log("r1")], texts), include_content=True)

    [message] = sessions["s1"]["messages"]
    assert (message["prompt"], message["reply"], message["state"]) == (
        None,
        reply,
        state,
    )


async def test_a_request_with_no_stored_row_has_no_text() -> None:
    sessions = await _collect(_Proxy([_log("r1")]), include_content=True)

    [message] = sessions["s1"]["messages"]
    assert message["prompt"] is None and message["reply"] is None


@pytest.mark.parametrize("malformed", [{"parts": None}, "hello", None])
async def test_a_malformed_prompt_does_not_stop_the_sync(
    malformed: object, warnings: list[str]
) -> None:
    logs = [_log("bad", "s1"), _log("good", "s2")]
    texts = {"bad": _text(malformed), "good": _text(_message("hello"))}

    sessions = await _collect(_Proxy(logs, texts), include_content=True)

    [message] = sessions["s1"]["messages"]
    assert (message["prompt"], message["reply"]) == (None, "a reply")
    assert sessions["s2"]["messages"][0]["prompt"] == "hello"
    [warning] = warnings
    assert "LiteLLM request bad" in warning


async def test_an_unreadable_text_response_stops_the_sync() -> None:
    proxy = _Proxy([_log("r1")], {"r1": "not a list"})

    with pytest.raises(LitellmResponseError, match="from spend/logs at"):
        await _collect(proxy, include_content=True)


async def test_text_reads_are_shared_across_sessions() -> None:
    count = MAX_CONCURRENT_TEXT_READS * 2
    logs = [_log(f"r{number}", f"s{number}") for number in range(count)]
    texts = {
        f"r{number}": _text(_message(f"prompt {number}")) for number in range(count)
    }
    proxy = _Proxy(logs, texts)

    sessions = await _collect(proxy, include_content=True)

    assert proxy.most_reading == MAX_CONCURRENT_TEXT_READS
    assert {
        session_id: record["messages"][0]["prompt"]
        for session_id, record in sessions.items()
    } == {f"s{number}": f"prompt {number}" for number in range(count)}


async def test_a_large_session_keeps_its_newest_messages(warnings: list[str]) -> None:
    count = 50
    logs = [
        _log(f"r{number}", startTime=f"2026-12-31T08:00:{number:02}Z")
        for number in range(count)
    ]
    texts = {
        f"r{number}": _text(_message(f"{number} " + "x" * MAX_TEXT_CHARACTERS * 2), "")
        for number in range(count)
    }

    proxy = _Proxy(logs, texts)

    sessions = await _collect(proxy, include_content=True)

    messages = sessions["s1"]["messages"]
    # Reading stops once the session is full.
    assert len(proxy.params_of(SPEND_LOG_TEXT_ENDPOINT)) < count
    sent = [message["sent_at"] for message in messages]
    assert sent == sorted(sent)
    assert 0 < len(messages) < count == sessions["s1"]["request_count"]
    assert len(json.dumps(messages)) <= MAX_SESSION_TEXT_BYTES * 1.01
    assert messages[-1]["prompt"].startswith(f"{count - 1} ")
    assert messages[-1]["prompt"].endswith(
        f"[prompt cut at {MAX_TEXT_CHARACTERS} of {MAX_TEXT_CHARACTERS * 2 + 3} characters]"
    )
    assert f"Left out the {count - len(messages)} oldest messages" in warnings[0]


def _default_resource() -> LitellmSessionResourceConfig:
    raw = yaml.safe_load((PORT_DIR / "resources/port-app-config.yml").read_text())
    config = LitellmPortAppConfig.parse_obj(raw)
    [resource] = [r for r in config.resources if r.kind == ObjectKind.SESSION]
    assert isinstance(resource, LitellmSessionResourceConfig)
    return resource


def test_default_options_leave_the_text_out() -> None:
    resource = _default_resource()
    spec = resolve_spec(ObjectKind.SESSION)
    assert spec is not None

    assert spec.build_options(resource) == ListSessionOptions(
        lookback_days=30, include_content=False
    )
    resource.selector.include_content = True
    assert spec.build_options(resource) == ListSessionOptions(include_content=True)


def test_options_follow_the_mapping_of_the_resync() -> None:
    raw = yaml.safe_load((PORT_DIR / "resources/port-app-config.yml").read_text())
    config = LitellmPortAppConfig.parse_obj(raw)
    [session] = [r for r in config.resources if r.kind == ObjectKind.SESSION]
    session.selector.lookback_days = 7
    for agent in config.resources:
        if agent.kind == ObjectKind.AGENT:
            agent.selector.include_disabled = False
            agent.selector.query = '.agent_name != "retired"'
    spec = resolve_spec(ObjectKind.SESSION)
    assert spec is not None

    event = MagicMock()
    event.port_app_config = config
    with patch("litellm.core.registry.event", new=event):
        assert spec.build_options(session) == ListSessionOptions(
            lookback_days=7,
            agent_filters=[
                AgentFilter(query='.agent_name != "retired"', include_disabled=False)
            ],
        )


async def test_default_mapping_reads_the_exported_record() -> None:
    example = json.loads((PORT_DIR / "examples/session/a.json").read_text())
    agent_id = example["agent_ids"][0]
    log = _log(
        "r1",
        example["session_id"],
        agent_id=agent_id,
        startTime=example["started_at"],
        endTime=example["updated_at"],
        spend=example["spend"],
        prompt_tokens=example["prompt_tokens"],
        completion_tokens=example["completion_tokens"],
    )
    [message] = example["messages"]
    texts = {"r1": _text(_message(message["prompt"]), message["reply"])}
    proxy = _Proxy([log], texts, agents=[{"agent_id": agent_id}])
    sessions = await _collect(proxy, include_content=True)
    assert sessions == {example["session_id"]: example}

    mappings = _default_resource().port.entity.mappings

    def run(expression: object, record: dict[str, Any] = example) -> Any:
        assert isinstance(expression, str)
        return jq.compile(expression).input_value(record).first()

    assert run(mappings.identifier) == "support-4821"
    session_ids = ["chat a", "chat#a", "chat-a", "chat=20a", "a~b", "客户一", "客户二"]
    identifiers = {run(mappings.identifier, {"session_id": s}) for s in session_ids}
    assert len(identifiers) == len(session_ids)
    assert all(re.fullmatch(r"[A-Za-z0-9@_.+:/=-]+", i) for i in identifiers)
    uuid = "4f1c2d3e-aaaa-4bbb-8ccc-1234567890ab"
    assert run(mappings.identifier, {"session_id": uuid}) == uuid
    assert run(mappings.relations["agents"]) == [agent_id]
    blueprints = json.loads((PORT_DIR / "resources/blueprints.json").read_text())
    [blueprint] = [b for b in blueprints if b["identifier"] == run(mappings.blueprint)]
    assert mappings.properties.keys() == blueprint["schema"]["properties"].keys()
    assert mappings.relations.keys() == blueprint["relations"].keys()
    assert all(run(value) is not None for value in mappings.properties.values())
