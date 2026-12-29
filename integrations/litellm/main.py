from loguru import logger

from port_ocean.context.event import event
from port_ocean.context.ocean import ocean
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from litellm.actions.registry import register_action_executors
from litellm.clients.client_factory import create_litellm_client
from litellm.core.resync import resync_kind


@ocean.on_start()
async def on_start() -> None:
    client = create_litellm_client()
    await client.check_connection()
    logger.info("Connected to LiteLLM at {}", client.base_url)


@ocean.on_resync()
async def resync(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    if event.resource_config is None:
        logger.warning("Skipping LiteLLM resync for {} with no resource config", kind)
        return
    async for batch in resync_kind(kind, event.resource_config):
        yield batch


register_action_executors()
