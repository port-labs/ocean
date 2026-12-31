from notion.core.exporters.abstract_exporter import BaseOptions


class SingleUserOptions(BaseOptions):
    user_id: str


class ListUserOptions(BaseOptions):
    pass
