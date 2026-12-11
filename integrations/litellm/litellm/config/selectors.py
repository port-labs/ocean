from pydantic.v1 import Field

from port_ocean.core.handlers.port_app_config.models import Selector


class LitellmAgentSelector(Selector):
    include_disabled: bool = Field(
        default=True,
        alias="includeDisabled",
        description="Sync agents that are disabled. Turn this off to keep only enabled agents.",
    )


class LitellmMcpServerSelector(Selector):
    pass


class LitellmSkillSelector(Selector):
    page_size: int = Field(
        default=100,
        alias="pageSize",
        ge=1,
        le=100,
        description=(
            "Page size for LiteLLM-hosted skills. The proxy does not return a usable "
            "next cursor for this provider, so one page is requested."
        ),
    )
