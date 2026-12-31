from typing import cast

from loguru import logger
from port_ocean.context.event import event
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from notion.core.resync import incremental_resync_kind, resync_kind
from notion.webhook.registry import register_live_events
from notion.webhook.webhook_processors.verification_webhook_processor import (
    is_oauth_installation,
)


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
    logger.info("Starting the Notion integration")
    if is_oauth_installation():
        logger.info(
            "Installed with OAuth: Port's Notion app delivers live events, "
            "so there is no webhook subscription to create"
        )
    elif ocean.app.base_url:
        logger.info(
            "Notion webhook subscriptions should point at "
            f"{ocean.app.base_url.rstrip('/')}/integration/webhook"
        )


register_live_events()
