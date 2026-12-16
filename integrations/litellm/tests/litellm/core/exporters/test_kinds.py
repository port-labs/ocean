from collections.abc import AsyncIterator
from typing import cast

import pytest
from port_ocean.core.ocean_types import RAW_ITEM

from litellm.clients.http.litellm_client import LiteLLMClient

from litellm.core.exporters.agent.exporter import (
    AGENTS_ENDPOINT,
    SKILL_LOOKUP_LIMIT,
    AgentExporter,
)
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
from litellm.helpers.exceptions import LitellmResponseError, MissingScopeError
from litellm.helpers.redaction import redact_url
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
        (
            SKILLS_ENDPOINT,
            {"custom_llm_provider": SKILL_PROVIDER, "limit": SKILL_LOOKUP_LIMIT},
        ),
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


async def test_agents_get_no_mcp_relations_when_mcp_listing_is_forbidden() -> None:
    exporter = AgentExporter(
        cast(LiteLLMClient, _McpForbidden(MissingScopeError(MCP_SERVERS_ENDPOINT)))
    )

    batches = [batch async for batch in exporter.get_resources(ListAgentOptions())]

    # Unchecked references would make Port create empty MCP server entities.
    assert batches[0][0]["object_permission"]["mcp_servers"] == []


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

    assert servers == [[{"server_id": "mcp_local"}]]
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

    # The record stays; a nested value of an unexpected shape is left out
    # because it could hold anything.
    assert batches == [
        [
            {
                "agent_id": "a",
                "enabled": "yes",
                "execution_mode": {"mode": "autonomous"},
                "agent_card_params": {},
            }
        ]
    ]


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


class _SkillRoutes:
    """Agents and skills are listed; listing skills can fail."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    async def send_list_request(
        self, endpoint: str, params: dict[str, object] | None = None
    ) -> list[RAW_ITEM]:
        del params
        if endpoint == SKILLS_ENDPOINT:
            if self.error is not None:
                raise self.error
            return [{"id": "skill-triage"}, {"id": "skill-runbook"}]
        if endpoint == MCP_SERVERS_ENDPOINT:
            return []
        return [
            {
                "agent_id": "assistant",
                "litellm_params": {
                    "model": "gpt-4o",
                    "skill_ids": ["skill-triage", "typo-skill", "skill-triage"],
                },
            }
        ]


async def test_agent_skill_relations_drop_ids_that_match_no_skill() -> None:
    exporter = AgentExporter(cast(LiteLLMClient, _SkillRoutes()))

    batches = [batch async for batch in exporter.get_resources(ListAgentOptions())]

    assert batches[0][0]["litellm_params"] == {
        "model": "gpt-4o",
        "skill_ids": ["skill-triage"],
    }


@pytest.mark.parametrize(
    "error",
    [
        MissingScopeError(SKILLS_ENDPOINT),
        LitellmResponseError("more skills than one page holds"),
    ],
)
async def test_agents_get_no_skill_relations_when_skills_cannot_be_listed(
    error: Exception,
) -> None:
    exporter = AgentExporter(cast(LiteLLMClient, _SkillRoutes(error)))

    batches = [batch async for batch in exporter.get_resources(ListAgentOptions())]

    assert batches[0][0]["litellm_params"] == {"model": "gpt-4o", "skill_ids": []}


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            "https://mcp.example.com/workspaces/harborline-incident-response-team-2026/mcp",
            "https://mcp.example.com/workspaces/harborline-incident-response-team-2026/mcp",
        ),
        (
            "https://mcp.example.com/mcp?project=platform-engineering-observability-stack",
            "https://mcp.example.com/mcp?project=platform-engineering-observability-stack",
        ),
        (
            "https://mcp.example.com/hooks/3f9a1c7e2b4d6f8a0c1e3b5d7f9a2c4e",
            "https://mcp.example.com/hooks/redacted",
        ),
        (
            "https://mcp.example.com/t/ghp_AbC9xYz12QwErTy7UiOp3AsDfGh8JkLzQw",
            "https://mcp.example.com/t/redacted",
        ),
    ],
)
def test_long_readable_names_in_urls_are_kept(url: str, expected: str) -> None:
    assert redact_url(url) == expected


async def test_only_listed_fields_reach_port() -> None:
    """Fields outside the allowlist are dropped, including unknown new ones."""
    agent = {
        "agent_id": "a",
        "agent_name": "helpdesk",
        "future_secret_field": "sk-live",
        "identity": {"client_id": "id", "tenant_id": "t"},
        "litellm_params": {
            "model": "gpt-4o",
            "owner_team": "platform",
            "api_key": "sk-live",
            "vertex_credentials": "{...}",
            "aws_secret_access_key": "secret",
            "db_password": "secret",
            "custom_auth_token": "secret",
            "max_tokens": 1000,
            "nested": [{"client_secret": "secret", "region": "eu"}],
        },
        "agent_card_params": {
            "name": "helpdesk",
            "url": "https://agents.example/a2a?token=abc&team=it",
            "documentationUrl": "https://user:pw@docs.example/helpdesk",
            "provider": {"organization": "IT", "url": "https://it.example"},
            "securitySchemes": {"apiKey": {"value": "secret"}},
            "signatures": [{"signature": "secret"}],
            "skills": [{"id": "chat", "name": "Chat", "security": [{"k": []}]}],
            "supportedInterfaces": [
                {"url": "https://agents.example/a2a?api_key=sk-x", "tenant": "t"}
            ],
        },
    }
    exporter = AgentExporter(cast(LiteLLMClient, _Pages([[agent]])))

    batches = [batch async for batch in exporter.get_resources(ListAgentOptions())]

    assert batches == [
        [
            {
                "agent_id": "a",
                "agent_name": "helpdesk",
                "agent_card_params": {
                    "name": "helpdesk",
                    "url": "https://agents.example/a2a?team=it",
                    "documentationUrl": "https://docs.example/helpdesk",
                    "provider": {"organization": "IT", "url": "https://it.example"},
                    "supportedInterfaces": [{"url": "https://agents.example/a2a"}],
                    "skills": [{"id": "chat", "name": "Chat"}],
                },
                "litellm_params": {
                    "model": "gpt-4o",
                    "owner_team": "platform",
                    "max_tokens": 1000,
                    "nested": [{"region": "eu"}],
                },
            }
        ]
    ]


async def test_mcp_server_unknown_and_auth_fields_are_dropped() -> None:
    server = {
        "server_id": "mcp_jira",
        "server_name": "jira",
        "auth_type": "oauth2",
        "token_url": "https://auth.example/token",
        "authorization_url": "https://auth.example/authorize",
        "health_check_error": "401 for https://jira.example/mcp?token=abc",
        "mcp_info": {"server_name": "jira", "logo_url": "x", "secret": "s"},
        "brand_new_field": "sk-live",
    }
    exporter = McpServerExporter(cast(LiteLLMClient, _Pages([[server]])))

    batches = [batch async for batch in exporter.get_resources(ListMcpServerOptions())]

    assert batches == [
        [
            {
                "server_id": "mcp_jira",
                "server_name": "jira",
                "auth_type": "oauth2",
                "mcp_info": {"server_name": "jira"},
            }
        ]
    ]
