from notion.core.exporters.abstract_exporter import BaseOptions


class SingleCommentOptions(BaseOptions):
    comment_id: str


class ListCommentOptions(BaseOptions):
    # Same meaning as the page kind: empty means every shared page.
    data_source_ids: list[str] = []
