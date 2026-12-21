from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from port_ocean.core.handlers.port_app_config.models import ResourceConfig

from litellm.config.resources import (
    LitellmAgentResourceConfig,
    LitellmMemoryResourceConfig,
    LitellmModelCostResourceConfig,
    LitellmSkillResourceConfig,
)
from litellm.core.exporters.abstract_exporter import AbstractExporter, BaseOptions
from litellm.core.exporters.agent.exporter import AgentExporter
from litellm.core.exporters.agent.options import ListAgentOptions
from litellm.core.exporters.mcp_server.exporter import McpServerExporter
from litellm.core.exporters.memory.exporter import MemoryExporter
from litellm.core.exporters.memory.options import ListMemoryOptions
from litellm.core.exporters.mcp_server.options import ListMcpServerOptions
from litellm.core.exporters.model_cost.exporter import ModelCostExporter
from litellm.core.exporters.model_cost.options import ListModelCostOptions
from litellm.core.exporters.skill.exporter import SkillExporter
from litellm.core.exporters.skill.options import ListSkillOptions
from litellm.kinds import ObjectKind


@dataclass(frozen=True)
class KindSpec:
    exporter: type[AbstractExporter[Any]]
    build_options: Callable[[ResourceConfig], BaseOptions]


def _agent_options(resource_config: ResourceConfig) -> ListAgentOptions:
    if isinstance(resource_config, LitellmAgentResourceConfig):
        return ListAgentOptions(
            include_disabled=resource_config.selector.include_disabled
        )
    return ListAgentOptions()


def _mcp_server_options(_resource_config: ResourceConfig) -> ListMcpServerOptions:
    return ListMcpServerOptions()


def _skill_options(resource_config: ResourceConfig) -> ListSkillOptions:
    if isinstance(resource_config, LitellmSkillResourceConfig):
        return ListSkillOptions(page_size=resource_config.selector.page_size)
    return ListSkillOptions()


def _memory_options(resource_config: ResourceConfig) -> ListMemoryOptions:
    if isinstance(resource_config, LitellmMemoryResourceConfig):
        return ListMemoryOptions(include_value=resource_config.selector.include_value)
    return ListMemoryOptions()


def _model_cost_options(resource_config: ResourceConfig) -> ListModelCostOptions:
    if isinstance(resource_config, LitellmModelCostResourceConfig):
        return ListModelCostOptions(
            lookback_days=resource_config.selector.lookback_days
        )
    return ListModelCostOptions()


# Keyed by ObjectKind members, which are strings, so a raw kind looks up directly.
KIND_REGISTRY: dict[str, KindSpec] = {
    ObjectKind.AGENT: KindSpec(exporter=AgentExporter, build_options=_agent_options),
    ObjectKind.MCP_SERVER: KindSpec(
        exporter=McpServerExporter, build_options=_mcp_server_options
    ),
    ObjectKind.SKILL: KindSpec(exporter=SkillExporter, build_options=_skill_options),
    ObjectKind.MEMORY: KindSpec(exporter=MemoryExporter, build_options=_memory_options),
    ObjectKind.MODEL_COST: KindSpec(
        exporter=ModelCostExporter, build_options=_model_cost_options
    ),
}


def resolve_spec(kind: str) -> KindSpec | None:
    return KIND_REGISTRY.get(kind)
