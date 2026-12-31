from datetime import datetime

from notion.core.exporters.abstract_exporter import BaseOptions


class SingleDataSourceOptions(BaseOptions):
    data_source_id: str


class ListDataSourceOptions(BaseOptions):
    # Set on incremental resyncs: only data sources edited since this cursor.
    edited_since: datetime | None = None
