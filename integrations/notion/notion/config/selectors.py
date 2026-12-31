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
            "one API call per page, which counts against Notion's rate limit, so "
            "narrowing this speeds up the resync."
        ),
    )
    include_inline_comments: bool = Field(
        default=False,
        alias="includeInlineComments",
        title="Include inline comments",
        description=(
            "Also sync comments on a page's text and blocks, not only its "
            "page-level discussion. Notion lists these per block, so the resync "
            "reads every block of every selected page, one API call per block. "
            "That uses much more of Notion's rate limit (3 requests a second) and "
            "makes the resync take longer: narrow it with dataSourceIds."
        ),
    )
