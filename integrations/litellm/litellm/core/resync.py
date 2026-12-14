from loguru import logger

from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from litellm.clients.client_factory import create_litellm_client
from litellm.core.registry import resolve_spec


async def resync_kind(
    kind: str, resource_config: ResourceConfig
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    spec = resolve_spec(kind)
    if spec is None:
        logger.warning("Unsupported LiteLLM kind {}, skipping", kind)
        return
    exporter = spec.exporter(create_litellm_client())
    async for batch in exporter.get_resources(spec.build_options(resource_config)):
        yield batch
