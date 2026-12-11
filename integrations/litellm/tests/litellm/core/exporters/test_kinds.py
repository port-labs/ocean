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
from litellm.core.exporters.skill.options import ListSkillOptions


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


async def test_disabled_agents_are_kept_by_default() -> None:
    client = _Pages(
        [[{"agent_id": "on", "enabled": True}, {"agent_id": "off", "enabled": False}]]
    )
    exporter = AgentExporter(cast(LiteLLMClient, client))

    batches = [batch async for batch in exporter.get_resources(ListAgentOptions())]

    assert client.calls == [(AGENTS_ENDPOINT, None)]
    assert batches == [
        [
            {"agent_id": "on", "enabled": True},
            {"agent_id": "off", "enabled": False},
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
                    "credentials": {"token": "secret"},
                    "static_headers": {"Authorization": "Bearer secret"},
                    "env": {"API_KEY": "secret"},
                }
            ]
        ]
    )
    exporter = McpServerExporter(cast(LiteLLMClient, client))

    batches = [batch async for batch in exporter.get_resources(ListMcpServerOptions())]

    assert client.calls == [(MCP_SERVERS_ENDPOINT, None)]
    assert batches == [[{"server_id": "mcp_pagerduty", "alias": "pagerduty"}]]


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
