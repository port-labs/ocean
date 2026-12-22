from collections.abc import AsyncIterator

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.mcp_server.models import LiteLLMMcpServer
from litellm.core.exporters.mcp_server.options import ListMcpServerOptions
from litellm.helpers.records import has_identifier
from litellm.helpers.redaction import MCP_SERVER_FIELDS, keep_fields

MCP_SERVERS_ENDPOINT = "v1/mcp/server"


def public_mcp_server(item: RAW_ITEM) -> RAW_ITEM | None:
    if not has_identifier(item, LiteLLMMcpServer, MCP_SERVERS_ENDPOINT):
        return None
    return keep_fields(item, MCP_SERVER_FIELDS)


class McpServerExporter(AbstractExporter[ListMcpServerOptions]):
    async def get_resources(
        self, options: ListMcpServerOptions
    ) -> AsyncIterator[list[RAW_ITEM]]:
        items = await self.client.send_list_request(MCP_SERVERS_ENDPOINT)
        yield [
            server for item in items if (server := public_mcp_server(item)) is not None
        ]
