from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from port_ocean.core.handlers.port_app_config.models import ResourceConfig

from notion.config.resources import (
    NotionCommentResourceConfig,
    NotionPageResourceConfig,
)
from notion.core.exporters.abstract_exporter import AbstractExporter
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
    build_options: Callable[[ResourceConfig], Any]


def _page_options(config: ResourceConfig) -> ListPageOptions:
    selector = cast(NotionPageResourceConfig, config).selector
    return ListPageOptions(data_source_ids=selector.data_source_ids)


def _comment_options(config: ResourceConfig) -> ListCommentOptions:
    selector = cast(NotionCommentResourceConfig, config).selector
    return ListCommentOptions(data_source_ids=selector.data_source_ids)


KIND_REGISTRY: dict[ObjectKind, KindSpec] = {
    ObjectKind.USER: KindSpec(UserExporter, lambda _: ListUserOptions()),
    ObjectKind.DATABASE: KindSpec(DatabaseExporter, lambda _: ListDatabaseOptions()),
    ObjectKind.DATA_SOURCE: KindSpec(
        DataSourceExporter, lambda _: ListDataSourceOptions()
    ),
    ObjectKind.PAGE: KindSpec(PageExporter, _page_options),
    ObjectKind.COMMENT: KindSpec(CommentExporter, _comment_options),
}


def resolve_spec(kind: str) -> KindSpec | None:
    try:
        return KIND_REGISTRY[ObjectKind(kind)]
    except ValueError:
        return None
