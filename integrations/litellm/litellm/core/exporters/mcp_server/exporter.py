from collections.abc import AsyncIterator

from pydantic import ValidationError

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.mcp_server.models import LiteLLMMcpServer
from litellm.core.exporters.mcp_server.options import ListMcpServerOptions
from litellm.helpers.exceptions import LitellmRecordError
from litellm.helpers.redaction import redact_url, strip_secret_fields

MCP_SERVERS_ENDPOINT = "v1/mcp/server"


def public_mcp_server(item: RAW_ITEM) -> RAW_ITEM:
    cleaned = strip_secret_fields(item)
    for key in ("url", "source_url"):
        value = cleaned.get(key)
        if isinstance(value, str):
            cleaned[key] = redact_url(value)
    try:
        parsed = LiteLLMMcpServer.model_validate(cleaned)
    except ValidationError as error:
        raise LitellmRecordError(MCP_SERVERS_ENDPOINT) from error
    return parsed.model_dump(exclude_none=True)


class McpServerExporter(AbstractExporter[ListMcpServerOptions]):
    async def get_resources(
        self, options: ListMcpServerOptions
    ) -> AsyncIterator[list[RAW_ITEM]]:
        async for batch in self.client.send_paginated_request(MCP_SERVERS_ENDPOINT):
            yield [public_mcp_server(item) for item in batch]
