from typing import ClassVar, Literal

from pydantic.v1 import Field

from port_ocean.core.handlers.port_app_config.models import ResourceConfig

from litellm.config.selectors import (
    LitellmAgentSelector,
    LitellmMcpServerSelector,
    LitellmSkillSelector,
)
from litellm.kinds import ObjectKind


class LitellmAgentResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.AGENT] = Field(description="A LiteLLM agent")
    selector: LitellmAgentSelector
    probe_permissions: ClassVar[tuple[str, ...]] = (
        "proxy admin, or a virtual key allowed to read agents",
    )


class LitellmMcpServerResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.MCP_SERVER] = Field(description="A LiteLLM MCP server")
    selector: LitellmMcpServerSelector
    probe_permissions: ClassVar[tuple[str, ...]] = (
        "proxy admin, or a virtual key allowed to read MCP servers",
    )


class LitellmSkillResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.SKILL] = Field(
        description="A skill stored by the LiteLLM proxy"
    )
    selector: LitellmSkillSelector
    probe_permissions: ClassVar[tuple[str, ...]] = (
        "proxy admin, and at least one model so the proxy router can list skills",
    )
