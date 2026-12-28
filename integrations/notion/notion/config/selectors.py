from port_ocean.core.handlers.port_app_config.models import Selector
from pydantic.v1 import Field, validator

from notion.helpers.ids import normalize_id


class DataSourceScopedSelector(Selector):
    """A selector that can narrow its kind to some data sources."""

    data_source_ids: list[str]

    @validator("data_source_ids", each_item=True, allow_reuse=True)
    def _normalize(cls, value: str) -> str:
        return normalize_id(value)


class NotionPageSelector(DataSourceScopedSelector):
    data_source_ids: list[str] = Field(
        default_factory=list,
        alias="dataSourceIds",
        title="Data source IDs",
        description=(
            "Sync only the pages of these data sources (the tables of a Notion "
            "database). Empty syncs every page shared with the integration."
        ),
    )


class NotionCommentSelector(DataSourceScopedSelector):
    data_source_ids: list[str] = Field(
        default_factory=list,
        alias="dataSourceIds",
        title="Data source IDs",
        description=(
            "Sync only comments on the pages of these data sources. Comments cost "
            "one API call per page, so narrowing this speeds up the resync."
        ),
    )
