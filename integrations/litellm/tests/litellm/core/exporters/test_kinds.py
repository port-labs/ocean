from collections.abc import AsyncIterator
from typing import cast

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
from litellm.core.exporters.skill.options import ListSkillOptions, SingleSkillOptions


class _Pages:
    def __init__(self, batches: list[list[RAW_ITEM]]) -> None:
        self.batches = batches
        self.calls: list[tuple[str, dict[str, object] | None]] = []

    def send_paginated_request(
        self, endpoint: str, params: dict[str, object] | None = None
    ) -> AsyncIterator[list[RAW_ITEM]]:
        self.calls.append((endpoint, params))

        async def _pages() -> AsyncIterator[list[RAW_ITEM]]:
            for batch in self.batches:
                yield batch

        return _pages()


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


async def test_skill_lookup_uses_the_proxy_provider() -> None:
    class _One:
        def __init__(self) -> None:
            self.calls: list[tuple[str, dict[str, object] | None]] = []

        async def send_api_request(
            self,
            endpoint: str,
            params: dict[str, object] | None = None,
            method: str = "GET",
            json_data: dict[str, object] | None = None,
            ignored_errors: list[object] | None = None,
        ) -> dict[str, object]:
            del method, json_data, ignored_errors
            self.calls.append((endpoint, params))
            return {"id": "litellm_skill_1", "display_title": "Triage"}

    client = _One()
    exporter = SkillExporter(cast(LiteLLMClient, client))

    item = await exporter.get_resource(SingleSkillOptions(skill_id="a/b"))

    assert client.calls == [
        (
            "v1/skills/a%2Fb",
            {"custom_llm_provider": SKILL_PROVIDER},
        )
    ]
    assert item["id"] == "litellm_skill_1"


async def test_agent_mcp_relations_use_server_ids() -> None:
    class _Routes:
        def __init__(self) -> None:
            self.calls: list[str] = []

        def send_paginated_request(
            self, endpoint: str, params: dict[str, object] | None = None
        ) -> AsyncIterator[list[RAW_ITEM]]:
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

            return _pages()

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
