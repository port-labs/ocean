from collections.abc import AsyncIterator

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.skill.options import ListSkillOptions, SingleSkillOptions

SKILLS_ENDPOINT = "v1/skills"
SKILL_PROVIDER = "litellm_proxy"


class SkillExporter(AbstractExporter[LiteLLMClient]):
    async def _get_resource(self, options: SingleSkillOptions) -> RAW_ITEM:  # type: ignore[override]
        async for batch in self.client.send_paginated_request(
            SKILLS_ENDPOINT,
            params={
                "custom_llm_provider": SKILL_PROVIDER,
                "limit": 100,
            },
        ):
            for item in batch:
                if item.get("id") == options.skill_id:
                    return item
        return {}

    async def _get_resources(  # type: ignore[override]
        self, options: ListSkillOptions
    ) -> AsyncIterator[list[RAW_ITEM]]:
        async for batch in self.client.send_paginated_request(
            SKILLS_ENDPOINT,
            params={
                "custom_llm_provider": SKILL_PROVIDER,
                "limit": options.page_size,
            },
        ):
            yield batch
