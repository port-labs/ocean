from typing import Literal

CommentType = Literal["comment", "review", "review-summary"]

ALL_PULL_REQUEST_COMMENT_TYPES: tuple[CommentType, ...] = (
    "comment",
    "review",
    "review-summary",
)
