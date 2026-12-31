from typing import cast

from loguru import logger
from port_ocean.context.event import event
from port_ocean.context.ocean import ocean
from port_ocean.core.incremental.cursor_context import active_incremental_cursor
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from notion.clients.client_factory import create_notion_client
from notion.config.resources import (
    NotionCommentResourceConfig,
    NotionPageResourceConfig,
)
from notion.core.exporters.comment import CommentExporter, ListCommentOptions
from notion.core.exporters.data_source import (
    DataSourceExporter,
    ListDataSourceOptions,
)
from notion.core.exporters.database import DatabaseExporter, ListDatabaseOptions
from notion.core.exporters.page import ListPageOptions, PageExporter
from notion.webhook.webhook_processors.verification_webhook_processor import (
    is_oauth_installation,
)
from notion.core.exporters.user import ListUserOptions, UserExporter
from notion.kinds import ObjectKind
from notion.webhook.registry import register_live_events


@ocean.on_resync(ObjectKind.USER)
async def resync_users(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    exporter = UserExporter(create_notion_client())
    async for batch in exporter.get_resources(ListUserOptions()):
        logger.info(f"Received {len(batch)} Notion users")
        yield batch


@ocean.on_resync(ObjectKind.DATABASE)
async def resync_databases(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    exporter = DatabaseExporter(create_notion_client())
    async for batch in exporter.get_resources(ListDatabaseOptions()):
        logger.info(f"Received {len(batch)} Notion databases")
        yield batch


@ocean.on_incremental_resync(ObjectKind.DATA_SOURCE)
@ocean.on_resync(ObjectKind.DATA_SOURCE)
async def resync_data_sources(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    # None on a full resync; incremental runs list only recent edits.
    options = ListDataSourceOptions(edited_since=active_incremental_cursor())
    exporter = DataSourceExporter(create_notion_client())
    async for batch in exporter.get_resources(options):
        logger.info(f"Received {len(batch)} Notion data sources")
        yield batch


@ocean.on_incremental_resync(ObjectKind.PAGE)
@ocean.on_resync(ObjectKind.PAGE)
async def resync_pages(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = cast(NotionPageResourceConfig, event.resource_config).selector
    options = ListPageOptions(
        data_source_ids=selector.data_source_ids,
        edited_since=active_incremental_cursor(),
    )
    async for batch in PageExporter(create_notion_client()).get_resources(options):
        logger.info(f"Received {len(batch)} Notion pages")
        yield batch


@ocean.on_resync(ObjectKind.COMMENT)
async def resync_comments(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = cast(NotionCommentResourceConfig, event.resource_config).selector
    options = ListCommentOptions(
        data_source_ids=selector.data_source_ids,
        include_inline=selector.include_inline_comments,
    )
    async for batch in CommentExporter(create_notion_client()).get_resources(options):
        logger.info(f"Received {len(batch)} Notion comments")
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
