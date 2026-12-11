from loguru import logger

from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from litellm.clients.client_factory import create_client
from litellm.core.registry import resolve_spec


async def resync_kind(
    kind: str, resource_config: ResourceConfig
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    spec = resolve_spec(kind)
    if spec is None:
        logger.warning("Unsupported LiteLLM kind {}, skipping", kind)
        return
    if spec.enabled_when is not None and not spec.enabled_when():
        logger.info("LiteLLM kind {} is disabled for this deployment, skipping", kind)
        return
    client = create_client(spec.client_type)
    options = spec.build_options(resource_config)
    exporter = spec.exporter(client)
    async for batch in exporter.get_resources(options):
        yield batch


async def incremental_resync_kind(
    kind: str, resource_config: ResourceConfig
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    spec = resolve_spec(kind)
    if spec is None or not spec.incremental:
        return
    async for batch in resync_kind(kind, resource_config):
        yield batch
