from collections.abc import AsyncIterator

from loguru import logger

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.agent.models import LiteLLMAgent
from litellm.core.exporters.agent.options import ListAgentOptions
from litellm.core.exporters.mcp_server.exporter import (
    MCP_SERVERS_ENDPOINT,
    public_mcp_server,
)
from litellm.helpers.exceptions import MissingScopeError
from litellm.helpers.records import has_identifier
from litellm.helpers.redaction import strip_secret_fields

AGENTS_ENDPOINT = "v1/agents"


def public_agent(item: RAW_ITEM) -> RAW_ITEM | None:
    if not has_identifier(item, LiteLLMAgent, AGENTS_ENDPOINT):
        return None
    return strip_secret_fields(item)


class AgentExporter(AbstractExporter[ListAgentOptions]):
    async def get_resources(
        self, options: ListAgentOptions
    ) -> AsyncIterator[list[RAW_ITEM]]:
        server_ids = await self._mcp_server_ids()
        agents = [
            resolve_mcp_servers(agent, server_ids)
            for item in await self.client.send_list_request(AGENTS_ENDPOINT)
            if (agent := public_agent(item)) is not None
        ]
        if not options.include_disabled:
            agents = [agent for agent in agents if agent.get("enabled") is not False]
        yield agents

    async def _mcp_server_ids(self) -> dict[str, str] | None:
        """Return the MCP server lookup, or None when the key cannot list servers.

        A key that can read agents but not MCP servers gets None, and agents
        keep the references the proxy sent. Any other failure stops the sync.
        """
        try:
            return await mcp_server_lookup(self.client)
        except MissingScopeError:
            logger.warning(
                "Cannot resolve LiteLLM agent MCP relations: the key cannot list MCP servers"
            )
            return None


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
        server for item in items if (server := public_mcp_server(item)) is not None
    ]
    lookup: dict[str, str] = {}
    for field in ("server_id", "alias", "server_name"):
        for server in servers:
            key = server.get(field)
            if isinstance(key, str) and key:
                lookup.setdefault(key, server["server_id"])
    return lookup


def resolve_mcp_servers(agent: RAW_ITEM, lookup: dict[str, str] | None) -> RAW_ITEM:
    permission = agent.get("object_permission")
    if lookup is None or not isinstance(permission, dict):
        return agent
    references = permission.get("mcp_servers")
    if not isinstance(references, list):
        return agent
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
