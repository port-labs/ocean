from loguru import logger
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from notion.clients.client_factory import create_notion_client
from notion.core.registry import resolve_spec


async def resync_kind(
    kind: str, resource_config: ResourceConfig
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Look the kind up in the registry and stream its exporter's batches."""
    spec = resolve_spec(kind)
    if spec is None:
        logger.warning(f"Kind {kind} isn't supported by the Notion integration")
        return
    exporter = spec.exporter(create_notion_client())
    async for batch in exporter.get_resources(spec.build_options(resource_config)):
        logger.info(f"Received {len(batch)} Notion {kind} items")
        yield batch
