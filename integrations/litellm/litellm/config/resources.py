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
    kind: Literal[ObjectKind.AGENT] = Field(
        title="Agent", description="An agent registered on the LiteLLM proxy"
    )
    selector: LitellmAgentSelector = Field(
        title="Selector", description="Which LiteLLM agents to sync"
    )
    probe_description: ClassVar[str | None] = (
        "Needs the proxy master key, or a virtual key allowed to read agents."
    )


class LitellmMcpServerResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.MCP_SERVER] = Field(
        title="MCP Server", description="An MCP server registered on the LiteLLM proxy"
    )
    selector: LitellmMcpServerSelector = Field(
        title="Selector", description="Which LiteLLM MCP servers to sync"
    )
    probe_description: ClassVar[str | None] = (
        "Needs the proxy master key, or a virtual key allowed to read MCP servers."
    )


class LitellmSkillResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.SKILL] = Field(
        title="Skill", description="A skill stored by the LiteLLM proxy"
    )
    selector: LitellmSkillSelector = Field(
        title="Selector", description="Which LiteLLM skills to sync"
    )
    probe_description: ClassVar[str | None] = (
        "Needs the proxy master key. The proxy must have at least one model so "
        "it can list skills."
    )
