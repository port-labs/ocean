from port_ocean.core.handlers.port_app_config.models import PortAppConfig
from pydantic.v1 import Field

from notion.config.resources import (
    NotionDatabaseResourceConfig,
    NotionDataSourceResourceConfig,
    NotionPageResourceConfig,
    NotionUserResourceConfig,
)


class NotionPortAppConfig(PortAppConfig):
    resources: list[
        NotionUserResourceConfig
        | NotionDatabaseResourceConfig
        | NotionDataSourceResourceConfig
        | NotionPageResourceConfig
    ] = Field(
        default_factory=list
    )  # type: ignore[assignment]
