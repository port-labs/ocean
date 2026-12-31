from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from port_ocean.context.event import event
from port_ocean.exceptions.context import EventContextNotFoundError
from port_ocean.core.handlers.port_app_config.models import ResourceConfig

from litellm.config.resources import (
    LitellmAgentResourceConfig,
    LitellmAgentUsageResourceConfig,
    LitellmMemoryResourceConfig,
    LitellmModelCostResourceConfig,
    LitellmSessionResourceConfig,
    LitellmSkillResourceConfig,
)
from litellm.core.exporters.abstract_exporter import AbstractExporter, BaseOptions
from litellm.core.exporters.agent.exporter import AgentExporter
from litellm.core.exporters.agent.options import ListAgentOptions
from litellm.core.exporters.agent_usage.exporter import AgentUsageExporter
from litellm.core.exporters.agent_usage.options import (
    AgentFilter,
    ListAgentUsageOptions,
)
from litellm.core.exporters.mcp_server.exporter import McpServerExporter
from litellm.core.exporters.memory.exporter import MemoryExporter
from litellm.core.exporters.memory.options import ListMemoryOptions
from litellm.core.exporters.mcp_server.options import ListMcpServerOptions
from litellm.core.exporters.model_cost.exporter import ModelCostExporter
from litellm.core.exporters.model_cost.options import ListModelCostOptions
from litellm.core.exporters.session.exporter import SessionExporter
from litellm.core.exporters.session.options import ListSessionOptions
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


def _synced_agent_resources() -> list[LitellmAgentResourceConfig] | None:
    """The agent resources of the running resync, or None outside one.

    Ocean sets the resync's whole mapping on the event before it resyncs any
    kind, and the per-kind resync hook gets only its own resource, so the
    event is the one place to read the agent kind's selectors from.
    """
    try:
        resources = event.port_app_config.resources
    except (EventContextNotFoundError, ValueError):
        # No event, or an event without the mapping ("Port app config is not set").
        return None
    return [r for r in resources if isinstance(r, LitellmAgentResourceConfig)]


def _agent_filters() -> list[AgentFilter] | None:
    # Usage relates only to agents the agent kind syncs: an agent the mapping
    # does not create would otherwise become an empty entity in Port.
    agent_resources = _synced_agent_resources()
    if agent_resources is None:
        return None
    return [
        AgentFilter(
            query=r.selector.query, include_disabled=r.selector.include_disabled
        )
        for r in agent_resources
    ]


def _agent_usage_options(resource_config: ResourceConfig) -> ListAgentUsageOptions:
    if isinstance(resource_config, LitellmAgentUsageResourceConfig):
        return ListAgentUsageOptions(
            lookback_days=resource_config.selector.lookback_days,
            agent_filters=_agent_filters(),
        )
    return ListAgentUsageOptions(agent_filters=_agent_filters())


def _session_options(resource_config: ResourceConfig) -> ListSessionOptions:
    if isinstance(resource_config, LitellmSessionResourceConfig):
        return ListSessionOptions(
            lookback_days=resource_config.selector.lookback_days,
            include_content=resource_config.selector.include_content,
            agent_filters=_agent_filters(),
        )
    return ListSessionOptions(agent_filters=_agent_filters())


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
    ObjectKind.AGENT_USAGE: KindSpec(
        exporter=AgentUsageExporter, build_options=_agent_usage_options
    ),
    ObjectKind.SESSION: KindSpec(
        exporter=SessionExporter, build_options=_session_options
    ),
}


def resolve_spec(kind: str) -> KindSpec | None:
    return KIND_REGISTRY.get(kind)
