from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from port_ocean.core.handlers.port_app_config.models import ResourceConfig

from litellm.clients.client_factory import ClientType
from litellm.config.resources import (
    LitellmAgentResourceConfig,
    LitellmSkillResourceConfig,
)
from litellm.core.exporters.abstract_exporter import AbstractExporter, BaseOptions
from litellm.core.exporters.agent.exporter import AgentExporter
from litellm.core.exporters.agent.options import ListAgentOptions
from litellm.core.exporters.mcp_server.exporter import McpServerExporter
from litellm.core.exporters.mcp_server.options import ListMcpServerOptions
from litellm.core.exporters.skill.exporter import SkillExporter
from litellm.core.exporters.skill.options import ListSkillOptions
from litellm.kinds import ObjectKind


@dataclass(frozen=True)
class KindSpec:
    exporter: type[AbstractExporter[Any]]
    build_options: Callable[[ResourceConfig], BaseOptions]
    client_type: ClientType = ClientType.HTTP
    incremental: bool = False
    enabled_when: Callable[[], bool] | None = None


def _agent_options(resource_config: ResourceConfig) -> ListAgentOptions:
    include_disabled = False
    if isinstance(resource_config, LitellmAgentResourceConfig):
        include_disabled = resource_config.selector.include_disabled
    return ListAgentOptions(include_disabled=include_disabled)


def _mcp_server_options(_resource_config: ResourceConfig) -> ListMcpServerOptions:
    return ListMcpServerOptions()


def _skill_options(resource_config: ResourceConfig) -> ListSkillOptions:
    page_size = 100
    if isinstance(resource_config, LitellmSkillResourceConfig):
        page_size = resource_config.selector.page_size
    return ListSkillOptions(page_size=page_size)


KIND_REGISTRY: dict[ObjectKind, KindSpec] = {
    ObjectKind.AGENT: KindSpec(exporter=AgentExporter, build_options=_agent_options),
    ObjectKind.MCP_SERVER: KindSpec(
        exporter=McpServerExporter, build_options=_mcp_server_options
    ),
    ObjectKind.SKILL: KindSpec(exporter=SkillExporter, build_options=_skill_options),
}
FALLBACK_SPEC: KindSpec | None = None


def resolve_spec(kind: str) -> KindSpec | None:
    if not ObjectKind.__members__:
        return FALLBACK_SPEC
    try:
        object_kind = ObjectKind(kind)
    except ValueError:
        return FALLBACK_SPEC
    return KIND_REGISTRY.get(object_kind, FALLBACK_SPEC)
