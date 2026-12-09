from loguru import logger
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from jfrog.clients.client_factory import create_jfrog_client
from jfrog.core.registry import KindSpec, resolve_spec


async def _export(
    kind: str, spec: KindSpec, resource_config: ResourceConfig
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    if spec.enabled_when is not None and not spec.enabled_when():
        logger.info(f"Kind {kind} is not enabled for this JFrog setup, skipping")
        return
    exporter = spec.exporter(create_jfrog_client(spec.client_type))
    options = spec.build_options(resource_config)
    async for batch in exporter.get_resources(options):
        logger.info(f"Yielding {len(batch)} JFrog {kind} items")
        yield batch


async def resync_kind(
    kind: str, resource_config: ResourceConfig
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    spec = resolve_spec(kind)
    if spec is None:
        logger.warning(f"Unsupported kind {kind}, skipping")
        return
    async for batch in _export(kind, spec, resource_config):
        yield batch


async def incremental_resync_kind(
    kind: str, resource_config: ResourceConfig
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    spec = resolve_spec(kind)
    if spec is None or not spec.incremental:
        # Full-resync-only kind: nothing to do incrementally.
        return
    async for batch in _export(kind, spec, resource_config):
        yield batch
