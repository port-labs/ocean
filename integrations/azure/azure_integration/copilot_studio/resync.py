"""Copilot Studio resync handlers, one @ocean.on_resync per kind (same pattern as foundry/resync.py).

Imported for its side effects from azure_integration.ocean.
"""

from typing import cast

from port_ocean.context.event import event
from port_ocean.context.ocean import ocean
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from azure_integration.copilot_studio.clients.client_factory import (
    get_configured_environment_urls,
    get_dataverse_client,
)
from azure_integration.copilot_studio.core.exporters.agent import AgentExporter
from azure_integration.copilot_studio.core.exporters.agent.options import (
    ListAgentsOptions,
)
from azure_integration.copilot_studio.core.exporters.agent_component import (
    AgentComponentExporter,
)
from azure_integration.copilot_studio.core.exporters.agent_component.options import (
    ListAgentComponentsOptions,
)
from azure_integration.copilot_studio.core.exporters.environment import (
    EnvironmentExporter,
)
from azure_integration.copilot_studio.core.exporters.environment.options import (
    ListEnvironmentsOptions,
)
from azure_integration.copilot_studio.kinds import (
    AgentComponentResourceConfig,
    ObjectKind,
)


@ocean.on_resync(ObjectKind.ENVIRONMENT)
async def resync_copilot_studio_environments(
    _kind: str,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    exporter = EnvironmentExporter(get_dataverse_client)
    async for batch in exporter.get_resources(
        ListEnvironmentsOptions(environment_urls=get_configured_environment_urls())
    ):
        yield batch


@ocean.on_resync(ObjectKind.AGENT)
async def resync_copilot_studio_agents(_kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    exporter = AgentExporter(get_dataverse_client)
    async for batch in exporter.get_resources(
        ListAgentsOptions(environment_urls=get_configured_environment_urls())
    ):
        yield batch


@ocean.on_resync(ObjectKind.AGENT_COMPONENT)
async def resync_copilot_studio_agent_components(
    _kind: str,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = cast(AgentComponentResourceConfig, event.resource_config).selector
    exporter = AgentComponentExporter(get_dataverse_client)
    async for batch in exporter.get_resources(
        ListAgentComponentsOptions(
            environment_urls=get_configured_environment_urls(),
            component_types=selector.component_types,
        )
    ):
        yield batch
