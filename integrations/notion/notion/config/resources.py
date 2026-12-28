from typing import Literal

from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from pydantic.v1 import Field

from notion.config.selectors import NotionCommentSelector, NotionPageSelector
from notion.kinds import ObjectKind


class NotionUserResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.USER] = Field(
        title="Notion User",
        description="Workspace members and bots. Needs a user information capability.",
    )


class NotionDatabaseResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.DATABASE] = Field(
        title="Notion Database",
        description="Database containers and the data sources they hold.",
    )


class NotionDataSourceResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.DATA_SOURCE] = Field(
        title="Notion Data Source",
        description="The tables inside a database, with their property schema.",
    )


class NotionPageResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.PAGE] = Field(
        title="Notion Page",
        description="Pages and database rows, with their properties such as status.",
    )
    selector: NotionPageSelector


class NotionCommentResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.COMMENT] = Field(
        title="Notion Comment",
        description="Open comments on pages. Needs the Read comments capability.",
    )
    selector: NotionCommentSelector
