from typing import cast

from loguru import logger
from port_ocean.context.event import event
from port_ocean.context.ocean import ocean
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from claude_managed_agents.actions.registry import register_action_executors
from claude_managed_agents.clients.client_factory import create_webhook_client
from port_ocean.utils.signal import signal_handler

from claude_managed_agents.stream_manager import (
    get_stream_manager,
    reattach_active_sessions,
)
from claude_managed_agents.exporter_factory import (
    create_agents_exporter,
    create_environments_exporter,
    create_memory_stores_exporter,
    create_sessions_exporter,
    create_skills_exporter,
    create_vaults_exporter,
)
from claude_managed_agents.integration import (
    AgentResourceConfig,
    EnvironmentResourceConfig,
    MemoryStoreResourceConfig,
    ObjectKind,
    SessionResourceConfig,
    VaultResourceConfig,
)
from claude_managed_agents.webhook_processors.registry import (
    register_live_events_webhooks,
)


@ocean.on_resync(ObjectKind.AGENT)
async def on_resync_agents(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = cast(AgentResourceConfig, event.resource_config).selector
    exporter = create_agents_exporter()
    async for page in exporter.get_paginated_resources(
        include_archived=selector.include_archived
    ):
        if page:
            yield page


@ocean.on_resync(ObjectKind.ENVIRONMENT)
async def on_resync_environments(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = cast(EnvironmentResourceConfig, event.resource_config).selector
    exporter = create_environments_exporter()
    async for page in exporter.get_paginated_resources(
        include_archived=selector.include_archived
    ):
        if page:
            yield page


@ocean.on_resync(ObjectKind.SESSION)
async def on_resync_sessions(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = cast(SessionResourceConfig, event.resource_config).selector
    exporter = create_sessions_exporter()
    async for page in exporter.get_paginated_resources(
        include_archived=selector.include_archived
    ):
        if page:
            yield page


@ocean.on_resync(ObjectKind.VAULT)
async def on_resync_vaults(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = cast(VaultResourceConfig, event.resource_config).selector
    exporter = create_vaults_exporter()
    async for page in exporter.get_paginated_resources(
        include_archived=selector.include_archived
    ):
        if page:
            yield page


@ocean.on_resync(ObjectKind.MEMORY_STORE)
async def on_resync_memory_stores(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = cast(MemoryStoreResourceConfig, event.resource_config).selector
    exporter = create_memory_stores_exporter()
    async for page in exporter.get_paginated_resources(
        include_archived=selector.include_archived
    ):
        if page:
            yield page


@ocean.on_resync(ObjectKind.SKILL)
async def on_resync_skills(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    exporter = create_skills_exporter()
    async for page in exporter.get_paginated_resources():
        if page:
            yield page


@ocean.on_start()
async def on_start() -> None:
    logger.info("Starting claude-managed-agents integration")

    event_listener = ocean.app.config.event_listener
    # Actions can run in a process that handles no webhooks (ACTIONS_ONLY), and that process streams the live logs.
    if event_listener.should_run_actions:
        manager = get_stream_manager()
        await manager.start()
        signal_handler.register(manager.stop)

    if not event_listener.should_process_webhooks:
        logger.info(
            "Skipping Claude webhook creation because the event listener "
            "does not process webhooks"
        )
        return

    base_url = ocean.app.base_url
    if not base_url:
        logger.warning(
            "Skipping Claude webhook creation because no base URL is configured. "
            "Set OCEAN__BASE_URL to enable live events."
        )
        return

    await create_webhook_client().upsert_webhook(base_url)

    if event_listener.should_run_actions:
        await reattach_active_sessions(get_stream_manager())


register_live_events_webhooks()
register_action_executors()
