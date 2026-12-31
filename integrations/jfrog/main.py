from typing import cast

from loguru import logger
from port_ocean.context.event import event
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from jfrog.core.resync import incremental_resync_kind, resync_kind
from jfrog.webhook.registry import register_live_events
from jfrog.webhook.subscriptions import setup_webhook_subscriptions


@ocean.on_resync()
async def resync(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    async for batch in resync_kind(kind, cast(ResourceConfig, event.resource_config)):
        yield batch


@ocean.on_incremental_resync()
async def incremental_resync(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    async for batch in incremental_resync_kind(
        kind, cast(ResourceConfig, event.resource_config)
    ):
        yield batch


@ocean.on_start()
async def on_start() -> None:
    logger.info("Starting JFrog integration")
    await setup_webhook_subscriptions()


register_live_events()
