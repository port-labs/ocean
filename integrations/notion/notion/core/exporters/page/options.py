from datetime import datetime

from notion.core.exporters.abstract_exporter import BaseOptions


class SinglePageOptions(BaseOptions):
    page_id: str


class ListPageOptions(BaseOptions):
    # Empty means every page shared with the integration, found through Search.
    data_source_ids: list[str] = []
    # Set on incremental resyncs: only pages edited since this cursor.
    edited_since: datetime | None = None
