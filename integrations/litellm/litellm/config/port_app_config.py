from pydantic.v1 import Field

from port_ocean.core.handlers.port_app_config.models import PortAppConfig

from litellm.config.resources import (
    LitellmAgentResourceConfig,
    LitellmAgentUsageResourceConfig,
    LitellmMcpServerResourceConfig,
    LitellmMemoryResourceConfig,
    LitellmModelCostResourceConfig,
    LitellmSkillResourceConfig,
)


class LitellmPortAppConfig(PortAppConfig):
    resources: list[
        LitellmAgentResourceConfig
        | LitellmMcpServerResourceConfig
        | LitellmSkillResourceConfig
        | LitellmMemoryResourceConfig
        | LitellmModelCostResourceConfig
        | LitellmAgentUsageResourceConfig
    ] = Field(
        title="Resources",
        description="LiteLLM kinds to sync into Port",
        default_factory=list,
    )  # type: ignore[assignment]
