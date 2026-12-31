"""The generic resync engine: look the kind up in the registry and run its exporter."""

from loguru import logger
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from notion.clients.client_factory import create_notion_client
from notion.core.registry import KIND_REGISTRY, KindSpec
from notion.kinds import ObjectKind


def _spec(kind: str) -> KindSpec | None:
    try:
        return KIND_REGISTRY[ObjectKind(kind)]
    except ValueError:
        logger.warning(f"Unsupported Notion kind {kind!r}, skipping")
        return None


async def resync_kind(
    kind: str, resource_config: ResourceConfig
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    spec = _spec(kind)
    if spec is None:
        return
    exporter = spec.exporter(create_notion_client())
    async for batch in exporter.get_resources(spec.build_options(resource_config)):
        logger.info(f"Received {len(batch)} Notion {kind} objects")
        yield batch


async def incremental_resync_kind(
    kind: str, resource_config: ResourceConfig
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Kinds without an incremental listing sync on full resyncs only."""
    spec = _spec(kind)
    if spec is None or not spec.incremental:
        return
    async for batch in resync_kind(kind, resource_config):
        yield batch
