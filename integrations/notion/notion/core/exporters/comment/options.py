from notion.core.exporters.abstract_exporter import BaseOptions


class SingleCommentOptions(BaseOptions):
    comment_id: str
    # Without it, an inline comment reads as absent, so live events stay in
    # step with a resync that doesn't list inline comments.
    include_inline: bool = False


class ListCommentOptions(BaseOptions):
    # Same meaning as the page kind: empty means every shared page.
    data_source_ids: list[str] = []
    include_inline: bool = False
