from collections.abc import AsyncIterator
from urllib.parse import quote

import httpx
from loguru import logger
from pydantic import ValidationError

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.agent.models import LiteLLMAgent
from litellm.core.exporters.agent.options import ListAgentOptions, SingleAgentOptions
from litellm.core.exporters.mcp_server.exporter import (
    MCP_SERVERS_ENDPOINT,
    public_mcp_server,
)
from litellm.helpers.exceptions import LitellmRecordError, MissingScopeError
from litellm.helpers.redaction import strip_secret_fields
from litellm.helpers.utils import IgnoredError

AGENTS_ENDPOINT = "v1/agents"
AGENT_ENDPOINT = "v1/agents/{agent_id}"
_MISSING = [IgnoredError(status=404, message="agent not found")]


def _string_ids(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    identifiers: list[str] = []
    for entry in value:
        if isinstance(entry, str) and entry:
            identifiers.append(entry)
        elif isinstance(entry, dict):
            identifier = entry.get("server_id") or entry.get("id")
            if isinstance(identifier, str) and identifier:
                identifiers.append(identifier)
    return identifiers


def public_agent(item: RAW_ITEM) -> RAW_ITEM:
    cleaned = strip_secret_fields(item)
    permission = cleaned.get("object_permission")
    if isinstance(permission, dict):
        permission = dict(permission)
        permission["mcp_servers"] = _string_ids(permission.get("mcp_servers"))
        cleaned["object_permission"] = permission
    params = cleaned.get("litellm_params")
    if isinstance(params, dict) and isinstance(params.get("skill_ids"), list):
        params = dict(params)
        params["skill_ids"] = _string_ids(params.get("skill_ids"))
        cleaned["litellm_params"] = params
    try:
        parsed = LiteLLMAgent.model_validate(cleaned)
    except ValidationError as error:
        raise LitellmRecordError(AGENTS_ENDPOINT) from error
    return parsed.model_dump(exclude_none=True)


class AgentExporter(AbstractExporter[LiteLLMClient]):
    async def _get_resource(self, options: SingleAgentOptions) -> RAW_ITEM:  # type: ignore[override]
        item = await self.client.send_api_request(
            AGENT_ENDPOINT.format(agent_id=quote(options.agent_id, safe="")),
            ignored_errors=_MISSING,
        )
        if not isinstance(item, dict) or not item:
            return {}
        return public_agent(item)

    async def _get_resources(  # type: ignore[override]
        self, options: ListAgentOptions
    ) -> AsyncIterator[list[RAW_ITEM]]:
        server_ids = await self._mcp_server_ids()
        async for batch in self.client.send_paginated_request(AGENTS_ENDPOINT):
            visible = [
                public_agent(_resolve_mcp_servers(item, server_ids)) for item in batch
            ]
            if options.include_disabled:
                yield visible
                continue
            yield [item for item in visible if item.get("enabled") is not False]

    async def _mcp_server_ids(self) -> dict[str, str] | None:
        lookup: dict[str, str] = {}
        try:
            async for batch in self.client.send_paginated_request(MCP_SERVERS_ENDPOINT):
                for item in batch:
                    _remember_server(lookup, item)
        except (MissingScopeError, httpx.HTTPStatusError) as error:
            status = (
                error.response.status_code
                if isinstance(error, httpx.HTTPStatusError)
                else 403
            )
            logger.warning(
                "Cannot resolve LiteLLM agent MCP relations because listing MCP servers failed: status={}",
                status,
            )
            return None
        return lookup


def _remember_server(lookup: dict[str, str], item: RAW_ITEM) -> None:
    try:
        server = public_mcp_server(item)
    except LitellmRecordError:
        return
    server_id = server["server_id"]
    if not isinstance(server_id, str) or not server_id:
        return
    lookup[server_id] = server_id
    for key in (server.get("alias"), server.get("server_name")):
        if isinstance(key, str) and key and key not in lookup:
            lookup[key] = server_id


def _resolve_mcp_servers(item: RAW_ITEM, lookup: dict[str, str] | None) -> RAW_ITEM:
    if lookup is None:
        return item
    permission = item.get("object_permission")
    if not isinstance(permission, dict):
        return item
    raw_servers = permission.get("mcp_servers")
    if not isinstance(raw_servers, list):
        return item
    resolved: list[str] = []
    for entry in raw_servers:
        key: object = entry
        if isinstance(entry, dict):
            key = (
                entry.get("server_id")
                or entry.get("id")
                or entry.get("alias")
                or entry.get("server_name")
            )
        if isinstance(key, str) and key in lookup:
            server_id = lookup[key]
            if server_id not in resolved:
                resolved.append(server_id)
            continue
        if isinstance(key, str) and key:
            logger.warning(
                "Skipping LiteLLM MCP relation {} because it does not match a server id, alias, or name",
                key,
            )
    updated = dict(item)
    updated_permission = dict(permission)
    updated_permission["mcp_servers"] = resolved
    updated["object_permission"] = updated_permission
    return updated
