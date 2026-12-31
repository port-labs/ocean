from notion.core.exporters.abstract_exporter import BaseOptions


class SingleDatabaseOptions(BaseOptions):
    database_id: str


class ListDatabaseOptions(BaseOptions):
    pass
