"""Every kind's exporter and how its options are built from the resource config.

Adding a kind is a new exporter folder plus one entry here; ``main.py`` doesn't
change.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.incremental.cursor_context import active_incremental_cursor

from notion.config.resources import (
    NotionCommentResourceConfig,
    NotionPageResourceConfig,
)
from notion.core.exporters.abstract_exporter import AbstractExporter, BaseOptions
from notion.core.exporters.comment import CommentExporter, ListCommentOptions
from notion.core.exporters.data_source import (
    DataSourceExporter,
    ListDataSourceOptions,
)
from notion.core.exporters.database import DatabaseExporter, ListDatabaseOptions
from notion.core.exporters.page import ListPageOptions, PageExporter
from notion.core.exporters.user import ListUserOptions, UserExporter
from notion.kinds import ObjectKind


@dataclass(frozen=True)
class KindSpec:
    exporter: type[AbstractExporter[Any]]
    # The only place that reads the selector. Exporters see options only.
    build_options: Callable[[ResourceConfig], BaseOptions]
    # The exporter lists only what changed since the incremental cursor.
    incremental: bool = False


def _page_options(config: ResourceConfig) -> ListPageOptions:
    selector = NotionPageResourceConfig.parse_obj(config.dict(by_alias=True)).selector
    return ListPageOptions(
        data_source_ids=selector.data_source_ids,
        # None on a full resync; incremental runs list only recent edits.
        edited_since=active_incremental_cursor(),
    )


def _comment_options(config: ResourceConfig) -> ListCommentOptions:
    selector = NotionCommentResourceConfig.parse_obj(
        config.dict(by_alias=True)
    ).selector
    return ListCommentOptions(
        data_source_ids=selector.data_source_ids,
        include_inline=selector.include_inline_comments,
    )


KIND_REGISTRY: dict[ObjectKind, KindSpec] = {
    ObjectKind.USER: KindSpec(UserExporter, lambda _: ListUserOptions()),
    ObjectKind.DATABASE: KindSpec(DatabaseExporter, lambda _: ListDatabaseOptions()),
    ObjectKind.DATA_SOURCE: KindSpec(
        DataSourceExporter,
        lambda _: ListDataSourceOptions(edited_since=active_incremental_cursor()),
        incremental=True,
    ),
    ObjectKind.PAGE: KindSpec(PageExporter, _page_options, incremental=True),
    ObjectKind.COMMENT: KindSpec(CommentExporter, _comment_options),
}
