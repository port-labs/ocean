from collections.abc import AsyncIterator

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.skill.models import LiteLLMSkill
from litellm.core.exporters.skill.options import ListSkillOptions
from litellm.helpers.records import has_identifier
from litellm.helpers.redaction import SKILL_FIELDS, keep_fields

SKILLS_ENDPOINT = "v1/skills"
SKILL_PROVIDER = "litellm_proxy"


def public_skill(item: RAW_ITEM) -> RAW_ITEM | None:
    if not has_identifier(item, LiteLLMSkill, SKILLS_ENDPOINT):
        return None
    return keep_fields(item, SKILL_FIELDS)


class SkillExporter(AbstractExporter[ListSkillOptions]):
    async def get_resources(
        self, options: ListSkillOptions
    ) -> AsyncIterator[list[RAW_ITEM]]:
        # The proxy ignores after_id and offset on this provider and always sends
        # next_page null, so every skill must fit in one page of `limit`.
        items = await self.client.send_list_request(
            SKILLS_ENDPOINT,
            params={
                "custom_llm_provider": SKILL_PROVIDER,
                "limit": options.page_size,
            },
        )
        yield [skill for item in items if (skill := public_skill(item)) is not None]
