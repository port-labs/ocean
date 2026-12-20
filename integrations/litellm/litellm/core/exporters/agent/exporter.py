from collections.abc import AsyncIterator

import httpx
from loguru import logger

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.agent.models import LiteLLMAgent, McpServerRef
from litellm.core.exporters.agent.options import ListAgentOptions
from litellm.core.exporters.mcp_server.exporter import (
    MCP_SERVERS_ENDPOINT,
    public_mcp_server,
)
from litellm.core.exporters.skill.exporter import (
    SKILL_PROVIDER,
    SKILLS_ENDPOINT,
    public_skill,
)
from litellm.helpers.exceptions import LitellmResponseError, MissingScopeError
from litellm.helpers.records import has_identifier
from litellm.helpers.redaction import AGENT_FIELDS, keep_fields

AGENTS_ENDPOINT = "v1/agents"
# The skill selector's maximum page size; the skill list cannot be paged.
SKILL_LOOKUP_LIMIT = 10000


def public_agent(item: RAW_ITEM) -> RAW_ITEM | None:
    if not has_identifier(item, LiteLLMAgent, AGENTS_ENDPOINT):
        return None
    return keep_fields(item, AGENT_FIELDS)


class AgentExporter(AbstractExporter[ListAgentOptions]):
    async def get_resources(
        self, options: ListAgentOptions
    ) -> AsyncIterator[list[RAW_ITEM]]:
        server_ids = await self._mcp_server_ids()
        skill_ids = await self._skill_ids()
        agents = [
            resolve_skills(resolve_mcp_servers(agent, server_ids), skill_ids)
            for item in await self.client.send_list_request(AGENTS_ENDPOINT)
            if (agent := public_agent(item)) is not None
        ]
        if not options.include_disabled:
            agents = [agent for agent in agents if agent.get("enabled") is not False]
        yield agents

    async def _mcp_server_ids(self) -> dict[str, str] | None:
        """Return the MCP server lookup, or None when the key cannot list servers.

        A key that can read agents but not MCP servers gets None, and agents
        get no MCP relations: the references cannot be checked, and an
        unchecked one would make Port create an empty MCP server entity. Any
        other failure stops the sync.
        """
        try:
            return await mcp_server_lookup(self.client)
        except MissingScopeError:
            logger.warning(
                "Skipping LiteLLM agent MCP relations: the key cannot list MCP servers"
            )
            return None

    async def _skill_ids(self) -> set[str] | None:
        return await skill_ids(self.client)


async def skill_ids(client: LiteLLMClient) -> set[str] | None:
    """Return the ids of the skills stored on the proxy.

    `litellm_params.skill_ids` is free-form: the proxy stores any string
    there. An id that matches no skill would make Port create an empty skill
    entity, so those ids are dropped. When the skills cannot be listed (no
    permission, no model on the proxy, or more skills than one page holds),
    agents get no skill relations and a warning is logged.
    """
    try:
        items = await client.send_list_request(
            SKILLS_ENDPOINT,
            params={
                "custom_llm_provider": SKILL_PROVIDER,
                "limit": SKILL_LOOKUP_LIMIT,
            },
        )
    except (MissingScopeError, LitellmResponseError, httpx.HTTPStatusError):
        logger.warning(
            "Skipping LiteLLM agent skill relations: the skills could not be listed"
        )
        return None
    return {skill["id"] for item in items if (skill := public_skill(item)) is not None}


def resolve_skills(agent: RAW_ITEM, skill_ids: set[str] | None) -> RAW_ITEM:
    params = agent.get("litellm_params")
    if not isinstance(params, dict):
        return agent
    references = params.get("skill_ids")
    if not isinstance(references, list):
        return agent
    if skill_ids is None:
        return {**agent, "litellm_params": {**params, "skill_ids": []}}
    known: list[str] = []
    for reference in references:
        if not isinstance(reference, str) or reference not in skill_ids:
            logger.warning(
                "Skipping LiteLLM skill relation {} because no skill has that id",
                reference,
            )
            continue
        if reference not in known:
            known.append(reference)
    return {**agent, "litellm_params": {**params, "skill_ids": known}}


async def mcp_server_lookup(client: LiteLLMClient) -> dict[str, str]:
    """Map every way an agent can name an MCP server to its server_id.

    `object_permission.mcp_servers` may hold a server_id or a name such as
    `github`; the proxy resolves it by server_id, then alias, then
    server_name (`resolve_mcp_server` and `get_mcp_server_by_name` on
    1.113.1). The lookup applies the same priority, so the Port relation
    always points at the server_id that identifies the MCP entity.
    """
    items = await client.send_list_request(MCP_SERVERS_ENDPOINT)
    servers = [
        McpServerRef.model_validate(public)
        for item in items
        if (public := public_mcp_server(item)) is not None
    ]
    lookup: dict[str, str] = {}
    for field in ("server_id", "alias", "server_name"):
        for server in servers:
            if key := getattr(server, field):
                lookup.setdefault(key, server.server_id)
    return lookup


def resolve_mcp_servers(agent: RAW_ITEM, lookup: dict[str, str] | None) -> RAW_ITEM:
    permission = agent.get("object_permission")
    if not isinstance(permission, dict):
        return agent
    references = permission.get("mcp_servers")
    if not isinstance(references, list):
        return agent
    if lookup is None:
        return {**agent, "object_permission": {**permission, "mcp_servers": []}}
    resolved: list[str] = []
    for reference in references:
        server_id = lookup.get(reference) if isinstance(reference, str) else None
        if server_id is None:
            logger.warning(
                "Skipping LiteLLM MCP relation {} because it does not match a server id, alias, or name",
                reference,
            )
            continue
        if server_id not in resolved:
            resolved.append(server_id)
    return {**agent, "object_permission": {**permission, "mcp_servers": resolved}}
