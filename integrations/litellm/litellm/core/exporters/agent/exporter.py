from collections.abc import AsyncIterator
from urllib.parse import quote

from pydantic import ValidationError

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.agent.models import LiteLLMAgent
from litellm.core.exporters.agent.options import ListAgentOptions, SingleAgentOptions
from litellm.helpers.exceptions import LitellmResponseError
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
        raise LitellmResponseError(AGENTS_ENDPOINT) from error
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
        async for batch in self.client.send_paginated_request(AGENTS_ENDPOINT):
            visible = [public_agent(item) for item in batch]
            if options.include_disabled:
                yield visible
                continue
            yield [item for item in visible if item.get("enabled") is not False]
