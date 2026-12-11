from collections.abc import AsyncIterator

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.mcp_server.options import (
    ListMcpServerOptions,
    SingleMcpServerOptions,
)

MCP_SERVERS_ENDPOINT = "v1/mcp/server"
MCP_SERVER_ENDPOINT = "v1/mcp/server/{server_id}"
_SECRET_FIELDS = frozenset({"credentials", "env", "env_vars", "static_headers"})


def public_mcp_server(item: RAW_ITEM) -> RAW_ITEM:
    return {key: value for key, value in item.items() if key not in _SECRET_FIELDS}


class McpServerExporter(AbstractExporter[LiteLLMClient]):
    async def _get_resource(self, options: SingleMcpServerOptions) -> RAW_ITEM:  # type: ignore[override]
        item = await self.client.send_api_request(
            MCP_SERVER_ENDPOINT.format(server_id=options.server_id)
        )
        if not isinstance(item, dict):
            return {}
        return public_mcp_server(item)

    async def _get_resources(  # type: ignore[override]
        self, options: ListMcpServerOptions
    ) -> AsyncIterator[list[RAW_ITEM]]:
        async for batch in self.client.send_paginated_request(MCP_SERVERS_ENDPOINT):
            yield [public_mcp_server(item) for item in batch]
