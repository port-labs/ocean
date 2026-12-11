from collections.abc import AsyncIterator
from urllib.parse import quote

from pydantic import ValidationError

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.core.exporters.abstract_exporter import AbstractExporter
from litellm.core.exporters.skill.models import LiteLLMSkill
from litellm.core.exporters.skill.options import ListSkillOptions, SingleSkillOptions
from litellm.helpers.exceptions import LitellmResponseError
from litellm.helpers.utils import IgnoredError

SKILLS_ENDPOINT = "v1/skills"
SKILL_ENDPOINT = "v1/skills/{skill_id}"
SKILL_PROVIDER = "litellm_proxy"
_MISSING = [IgnoredError(status=404, message="skill not found")]


def public_skill(item: RAW_ITEM) -> RAW_ITEM:
    try:
        parsed = LiteLLMSkill.model_validate(item)
    except ValidationError as error:
        raise LitellmResponseError(SKILLS_ENDPOINT) from error
    return parsed.model_dump(exclude_none=True)


class SkillExporter(AbstractExporter[LiteLLMClient]):
    async def _get_resource(self, options: SingleSkillOptions) -> RAW_ITEM:  # type: ignore[override]
        item = await self.client.send_api_request(
            SKILL_ENDPOINT.format(skill_id=quote(options.skill_id, safe="")),
            params={"custom_llm_provider": SKILL_PROVIDER},
            ignored_errors=_MISSING,
        )
        if not isinstance(item, dict) or not item:
            return {}
        return public_skill(item)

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
            yield [public_skill(item) for item in batch]
