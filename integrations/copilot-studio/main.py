from typing import cast

from loguru import logger
from port_ocean.context.event import event
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from copilot_studio.core.resync import incremental_resync_kind, resync_kind


@ocean.on_resync()
async def on_resync(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    # Ocean always sets the resource config for the kind being resynced.
    resource_config = cast(ResourceConfig, event.resource_config)
    async for batch in resync_kind(kind, resource_config):
        yield batch


@ocean.on_incremental_resync()
async def on_incremental_resync(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    resource_config = cast(ResourceConfig, event.resource_config)
    async for batch in incremental_resync_kind(kind, resource_config):
        yield batch


@ocean.on_start()
async def on_start() -> None:
    logger.info("Starting copilot-studio integration")
