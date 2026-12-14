from collections.abc import AsyncIterator

from pydantic import ValidationError

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.skill.models import LiteLLMSkill
from litellm.core.exporters.skill.options import ListSkillOptions
from litellm.helpers.exceptions import LitellmRecordError

SKILLS_ENDPOINT = "v1/skills"
SKILL_PROVIDER = "litellm_proxy"


def public_skill(item: RAW_ITEM) -> RAW_ITEM:
    try:
        parsed = LiteLLMSkill.model_validate(item)
    except ValidationError as error:
        raise LitellmRecordError(SKILLS_ENDPOINT) from error
    return parsed.model_dump(exclude_none=True)


class SkillExporter(AbstractExporter[ListSkillOptions]):
    async def get_resources(
        self, options: ListSkillOptions
    ) -> AsyncIterator[list[RAW_ITEM]]:
        # The proxy ignores after_id and offset on this provider and always sends
        # next_page null, so every skill must fit in one page of `limit`.
        async for batch in self.client.send_paginated_request(
            SKILLS_ENDPOINT,
            params={
                "custom_llm_provider": SKILL_PROVIDER,
                "limit": options.page_size,
            },
        ):
            yield [public_skill(item) for item in batch]
