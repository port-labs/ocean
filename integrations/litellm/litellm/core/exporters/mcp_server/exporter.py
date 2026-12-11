from collections.abc import AsyncIterator
from urllib.parse import quote

from pydantic import ValidationError

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.mcp_server.models import LiteLLMMcpServer
from litellm.core.exporters.mcp_server.options import (
    ListMcpServerOptions,
    SingleMcpServerOptions,
)
from litellm.helpers.exceptions import LitellmRecordError
from litellm.helpers.redaction import redact_url, strip_secret_fields
from litellm.helpers.utils import IgnoredError

MCP_SERVERS_ENDPOINT = "v1/mcp/server"
MCP_SERVER_ENDPOINT = "v1/mcp/server/{server_id}"
_MISSING = [IgnoredError(status=404, message="mcp server not found")]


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


class McpServerExporter(AbstractExporter[LiteLLMClient]):
    async def _get_resource(self, options: SingleMcpServerOptions) -> RAW_ITEM:  # type: ignore[override]
        item = await self.client.send_api_request(
            MCP_SERVER_ENDPOINT.format(server_id=quote(options.server_id, safe="")),
            ignored_errors=_MISSING,
        )
        if not isinstance(item, dict) or not item:
            return {}
        return public_mcp_server(item)

    async def _get_resources(  # type: ignore[override]
        self, options: ListMcpServerOptions
    ) -> AsyncIterator[list[RAW_ITEM]]:
        async for batch in self.client.send_paginated_request(MCP_SERVERS_ENDPOINT):
            yield [public_mcp_server(item) for item in batch]
