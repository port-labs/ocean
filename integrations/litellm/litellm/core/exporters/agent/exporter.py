from collections.abc import AsyncIterator

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.agent.options import ListAgentOptions, SingleAgentOptions

AGENTS_ENDPOINT = "v1/agents"
AGENT_ENDPOINT = "v1/agents/{agent_id}"


class AgentExporter(AbstractExporter[LiteLLMClient]):
    async def _get_resource(self, options: SingleAgentOptions) -> RAW_ITEM:  # type: ignore[override]
        item = await self.client.send_api_request(
            AGENT_ENDPOINT.format(agent_id=options.agent_id)
        )
        return item if isinstance(item, dict) else {}

    async def _get_resources(  # type: ignore[override]
        self, options: ListAgentOptions
    ) -> AsyncIterator[list[RAW_ITEM]]:
        async for batch in self.client.send_paginated_request(AGENTS_ENDPOINT):
            if options.include_disabled:
                yield batch
                continue
            yield [item for item in batch if item.get("enabled") is not False]
