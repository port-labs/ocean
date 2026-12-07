from loguru import logger
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from copilot_studio.clients.client_factory import get_client
from copilot_studio.core.registry import KindSpec, resolve_spec


async def _run(
    kind: str, spec: KindSpec, resource_config: ResourceConfig
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    if spec.enabled_when is not None and not spec.enabled_when():
        logger.info(f"Kind {kind} is disabled for this deployment, skipping")
        return
    exporter = spec.exporter(get_client(spec.client_type))
    async for batch in exporter.get_resources(spec.build_options(resource_config)):
        if batch:
            yield batch


async def resync_kind(
    kind: str, resource_config: ResourceConfig
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    spec = resolve_spec(kind)
    if spec is None:
        logger.warning(f"Unsupported kind {kind}, skipping")
        return
    async for batch in _run(kind, spec, resource_config):
        yield batch
