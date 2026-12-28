from notion.core.exporters.abstract_exporter import BaseOptions


class SingleCommentOptions(BaseOptions):
    comment_id: str
    # The page the comment belongs to, when the caller knows it (webhooks do).
    page_id: str | None = None


class ListCommentOptions(BaseOptions):
    # Same meaning as the page kind: empty means every shared page.
    data_source_ids: list[str] = []
