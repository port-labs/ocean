from typing import ClassVar, Literal

from pydantic.v1 import Field

from port_ocean.core.handlers.port_app_config.models import ResourceConfig

from litellm.config.selectors import (
    LitellmAgentSelector,
    LitellmAgentUsageSelector,
    LitellmMcpServerSelector,
    LitellmMemorySelector,
    LitellmModelCostSelector,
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


class LitellmMemoryResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.MEMORY] = Field(
        title="Memory", description="A memory entry stored by the LiteLLM proxy"
    )
    selector: LitellmMemorySelector = Field(
        title="Selector", description="Which LiteLLM memory entries to sync"
    )
    probe_description: ClassVar[str | None] = (
        "The proxy master key sees every entry. A virtual key sees only entries "
        "scoped to its own user or team."
    )


class LitellmModelCostResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.MODEL_COST] = Field(
        title="Model Cost",
        description="Daily spend and token usage per model on the LiteLLM proxy",
    )
    selector: LitellmModelCostSelector = Field(
        title="Selector", description="Which days of LiteLLM model spend to sync"
    )
    probe_description: ClassVar[str | None] = (
        "Needs the proxy master key or a proxy admin key, which see every "
        "user's spend. Any other key syncs only its own user's spend, without "
        "an error."
    )


class LitellmAgentUsageResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.AGENT_USAGE] = Field(
        title="Agent Usage",
        description="Daily A2A requests, tokens, and spend per agent on the LiteLLM proxy",
    )
    selector: LitellmAgentUsageSelector = Field(
        title="Selector", description="Which days of LiteLLM agent usage to sync"
    )
    probe_description: ClassVar[str | None] = (
        "Needs the proxy master key, which sees every agent's usage, and the "
        "right to read agents so usage can link to them."
    )
