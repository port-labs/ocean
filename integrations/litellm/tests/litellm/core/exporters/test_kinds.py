from collections.abc import AsyncIterator
from typing import cast

import pytest
from port_ocean.core.ocean_types import RAW_ITEM

from litellm.clients.http.litellm_client import LiteLLMClient

from litellm.core.exporters.agent.exporter import AGENTS_ENDPOINT, AgentExporter
from litellm.core.exporters.agent.options import ListAgentOptions
from litellm.core.exporters.mcp_server.exporter import (
    MCP_SERVERS_ENDPOINT,
    McpServerExporter,
)
from litellm.core.exporters.mcp_server.options import ListMcpServerOptions
from litellm.core.exporters.skill.exporter import (
    SKILL_PROVIDER,
    SKILLS_ENDPOINT,
    SkillExporter,
)
from litellm.core.exporters.skill.options import ListSkillOptions
from litellm.core.registry import KIND_REGISTRY, resolve_spec
from litellm.helpers.exceptions import MissingScopeError
from litellm.kinds import ObjectKind


class _Pages:
    def __init__(self, batches: list[list[RAW_ITEM]]) -> None:
        self.batches = batches
        self.calls: list[tuple[str, dict[str, object] | None]] = []

    async def send_list_request(
        self, endpoint: str, params: dict[str, object] | None = None
    ) -> list[RAW_ITEM]:
        self.calls.append((endpoint, params))

        async def _pages() -> AsyncIterator[list[RAW_ITEM]]:
            for batch in self.batches:
                yield batch

        return [item async for batch in _pages() for item in batch]


async def test_disabled_agents_are_skipped_unless_requested() -> None:
    client = _Pages(
        [[{"agent_id": "on", "enabled": True}, {"agent_id": "off", "enabled": False}]]
    )
    exporter = AgentExporter(cast(LiteLLMClient, client))

    batches = [batch async for batch in exporter.get_resources(ListAgentOptions())]

    assert client.calls == [
        (MCP_SERVERS_ENDPOINT, None),
        (AGENTS_ENDPOINT, None),
    ]
    assert batches == [[{"agent_id": "on", "enabled": True}]]


async def test_agents_drop_tokens_and_can_include_disabled() -> None:
    client = _Pages(
        [
            [
                {
                    "agent_id": "sre",
                    "agent_name": "SRE copilot",
                    "enabled": False,
                    "keys": [{"token": "secret", "key_alias": "platform"}],
                    "static_headers": {"Authorization": "Bearer secret"},
                    "kill_switch": {
                        "url": "https://ops.example/kill",
                        "method": "POST",
                        "headers": {"Authorization": "Bearer secret"},
                        "auth": {"type": "bearer", "token": "secret"},
                    },
                    "agent_card_params": {"securitySchemes": {"apiKey": "secret"}},
                }
            ]
        ]
    )
    exporter = AgentExporter(cast(LiteLLMClient, client))

    batches = [
        batch
        async for batch in exporter.get_resources(
            ListAgentOptions(include_disabled=True)
        )
    ]

    assert batches == [
        [
            {
                "agent_id": "sre",
                "agent_name": "SRE copilot",
                "enabled": False,
                "kill_switch": {
                    "url": "https://ops.example/kill",
                    "method": "POST",
                },
                "agent_card_params": {},
            }
        ]
    ]


async def test_disabled_agents_can_be_filtered() -> None:
    client = _Pages(
        [[{"agent_id": "on", "enabled": True}, {"agent_id": "off", "enabled": False}]]
    )
    exporter = AgentExporter(cast(LiteLLMClient, client))

    batches = [
        batch
        async for batch in exporter.get_resources(
            ListAgentOptions(include_disabled=False)
        )
    ]

    assert batches == [[{"agent_id": "on", "enabled": True}]]


async def test_mcp_servers_drop_credential_fields() -> None:
    client = _Pages(
        [
            [
                {
                    "server_id": "mcp_pagerduty",
                    "alias": "pagerduty",
                    "url": "https://user:secret@pagerduty.example/mcp?api_key=sk-live&region=us",
                    "credentials": {"client_secret": "secret", "client_id": "id"},
                    "static_headers": {"Authorization": "Bearer secret"},
                    "env": {"API_KEY": "secret"},
                    "env_vars": [{"name": "API_KEY", "value": "secret"}],
                }
            ]
        ]
    )
    exporter = McpServerExporter(cast(LiteLLMClient, client))

    batches = [batch async for batch in exporter.get_resources(ListMcpServerOptions())]

    assert client.calls == [(MCP_SERVERS_ENDPOINT, None)]
    assert batches == [
        [
            {
                "server_id": "mcp_pagerduty",
                "alias": "pagerduty",
                "url": "https://pagerduty.example/mcp?region=us",
            }
        ]
    ]


async def test_skills_request_the_proxy_provider() -> None:
    client = _Pages([[{"id": "litellm_skill_1", "display_title": "Triage"}]])
    exporter = SkillExporter(cast(LiteLLMClient, client))

    batches = [
        batch async for batch in exporter.get_resources(ListSkillOptions(page_size=50))
    ]

    assert client.calls == [
        (
            SKILLS_ENDPOINT,
            {"custom_llm_provider": SKILL_PROVIDER, "limit": 50},
        )
    ]
    assert batches == [[{"id": "litellm_skill_1", "display_title": "Triage"}]]


async def test_agent_mcp_relations_use_server_ids() -> None:
    class _Routes:
        def __init__(self) -> None:
            self.calls: list[str] = []

        async def send_list_request(
            self, endpoint: str, params: dict[str, object] | None = None
        ) -> list[RAW_ITEM]:
            del params
            self.calls.append(endpoint)

            async def _pages() -> AsyncIterator[list[RAW_ITEM]]:
                if endpoint == MCP_SERVERS_ENDPOINT:
                    yield [
                        {
                            "server_id": "75278076-bfd0-4602-9685-df4c8f3c398e",
                            "alias": "port",
                            "server_name": "port",
                        }
                    ]
                    return
                yield [
                    {
                        "agent_id": "assistant",
                        "agent_name": "Port assistant",
                        "object_permission": {
                            "mcp_servers": [
                                "port",
                                "75278076-bfd0-4602-9685-df4c8f3c398e",
                                "unknown-alias",
                            ]
                        },
                    }
                ]

            return [item async for batch in _pages() for item in batch]

    client = _Routes()
    exporter = AgentExporter(cast(LiteLLMClient, client))

    batches = [
        batch
        async for batch in exporter.get_resources(
            ListAgentOptions(include_disabled=True)
        )
    ]

    assert batches[0][0]["object_permission"]["mcp_servers"] == [
        "75278076-bfd0-4602-9685-df4c8f3c398e"
    ]


class _McpForbidden:
    """Agents are readable; listing MCP servers is forbidden."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    async def send_list_request(
        self, endpoint: str, params: dict[str, object] | None = None
    ) -> list[RAW_ITEM]:
        del params
        error = self.error

        async def _pages() -> AsyncIterator[list[RAW_ITEM]]:
            if endpoint == MCP_SERVERS_ENDPOINT:
                raise error
            yield [
                {
                    "agent_id": "assistant",
                    "object_permission": {"mcp_servers": ["mcp_jira"]},
                }
            ]

        return [item async for batch in _pages() for item in batch]


async def test_agents_keep_mcp_references_when_mcp_listing_is_forbidden() -> None:
    exporter = AgentExporter(
        cast(LiteLLMClient, _McpForbidden(MissingScopeError(MCP_SERVERS_ENDPOINT)))
    )

    batches = [batch async for batch in exporter.get_resources(ListAgentOptions())]

    assert batches[0][0]["object_permission"]["mcp_servers"] == ["mcp_jira"]


async def test_other_mcp_listing_failures_stop_the_agent_sync() -> None:
    exporter = AgentExporter(
        cast(LiteLLMClient, _McpForbidden(RuntimeError("proxy down")))
    )

    with pytest.raises(RuntimeError, match="proxy down"):
        _batches = [batch async for batch in exporter.get_resources(ListAgentOptions())]


async def test_token_lists_and_stdio_args_are_dropped() -> None:
    client = _Pages(
        [
            [
                {
                    "server_id": "mcp_local",
                    "command": "npx",
                    "args": ["server", "--token", "sk-secret"],
                }
            ]
        ]
    )
    exporter = McpServerExporter(cast(LiteLLMClient, client))
    agents = AgentExporter(
        cast(
            LiteLLMClient,
            _Pages(
                [
                    [
                        {
                            "agent_id": "a",
                            "object_permission": {"verification_tokens": ["t"]},
                        }
                    ]
                ]
            ),
        )
    )

    servers = [batch async for batch in exporter.get_resources(ListMcpServerOptions())]
    agent_batches = [
        batch
        async for batch in agents.get_resources(ListAgentOptions(include_disabled=True))
    ]

    assert servers == [[{"server_id": "mcp_local", "command": "npx"}]]
    assert "verification_tokens" not in agent_batches[0][0]["object_permission"]


def test_every_kind_is_registered() -> None:
    assert set(KIND_REGISTRY) == set(ObjectKind)
    assert all(resolve_spec(kind) is not None for kind in ObjectKind)


async def test_records_without_an_identifier_are_skipped() -> None:
    agents = AgentExporter(
        cast(
            LiteLLMClient,
            _Pages([[{"agent_id": "kept"}, {"agent_id": ""}, {"agent_name": "no id"}]]),
        )
    )
    servers = McpServerExporter(
        cast(LiteLLMClient, _Pages([[{"server_id": "kept"}, {"alias": "no id"}]]))
    )
    skills = SkillExporter(
        cast(LiteLLMClient, _Pages([[{"id": "kept"}, {"id": None}]]))
    )

    agent_batches = [
        batch
        async for batch in agents.get_resources(ListAgentOptions(include_disabled=True))
    ]
    server_batches = [
        batch async for batch in servers.get_resources(ListMcpServerOptions())
    ]
    skill_batches = [batch async for batch in skills.get_resources(ListSkillOptions())]

    assert agent_batches == [[{"agent_id": "kept"}]]
    assert server_batches == [[{"server_id": "kept"}]]
    assert skill_batches == [[{"id": "kept"}]]


async def test_unexpected_field_types_do_not_drop_the_record() -> None:
    drifted = {
        "agent_id": "a",
        "enabled": "yes",
        "execution_mode": {"mode": "autonomous"},
        "agent_card_params": {"skills": "not-a-list"},
    }
    exporter = AgentExporter(cast(LiteLLMClient, _Pages([[drifted]])))

    batches = [
        batch
        async for batch in exporter.get_resources(
            ListAgentOptions(include_disabled=True)
        )
    ]

    assert batches == [[drifted]]


async def test_mcp_references_resolve_like_the_proxy() -> None:
    """server_id wins over alias, and alias wins over another server's name."""

    class _Routes:
        async def send_list_request(
            self, endpoint: str, params: dict[str, object] | None = None
        ) -> list[RAW_ITEM]:
            del params

            async def _pages() -> AsyncIterator[list[RAW_ITEM]]:
                if endpoint == MCP_SERVERS_ENDPOINT:
                    yield [
                        {"server_id": "srv-a", "server_name": "github"},
                        {"server_id": "srv-b", "alias": "github"},
                        {"server_id": "srv-c", "alias": "srv-a"},
                    ]
                    return
                yield [
                    {
                        "agent_id": "a",
                        "object_permission": {"mcp_servers": ["github", "srv-a"]},
                    }
                ]

            return [item async for batch in _pages() for item in batch]

    exporter = AgentExporter(cast(LiteLLMClient, _Routes()))

    batches = [batch async for batch in exporter.get_resources(ListAgentOptions())]

    assert batches[0][0]["object_permission"]["mcp_servers"] == ["srv-b", "srv-a"]
