from notion.core.exporters.abstract_exporter import BaseOptions


class SingleDataSourceOptions(BaseOptions):
    data_source_id: str


class ListDataSourceOptions(BaseOptions):
    pass
