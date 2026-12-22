from typing import Any, Literal

CommentType = Literal["comment", "review", "review-summary"]

DEFAULT_PULL_REQUEST_COMMENT_TYPES: list[CommentType] = [
    "comment",
    "review",
    "review-summary",
]

ALL_PULL_REQUEST_COMMENT_TYPES: tuple[CommentType, ...] = tuple(
    DEFAULT_PULL_REQUEST_COMMENT_TYPES
)

COMMENT_WEBHOOK_HEADER_BY_TYPE: dict[CommentType, str] = {
    "comment": "issue_comment",
    "review": "pull_request_review_comment",
    "review-summary": "pull_request_review",
}

WEBHOOK_HEADER_TO_COMMENT_TYPE: dict[str, CommentType] = {
    header: comment_type
    for comment_type, header in COMMENT_WEBHOOK_HEADER_BY_TYPE.items()
}


def comment_type_for_webhook_header(header: str | None) -> CommentType | None:
    if header is None:
        return None
    return WEBHOOK_HEADER_TO_COMMENT_TYPE.get(header)


def is_dismissed_review_summary(raw: dict[str, Any]) -> bool:
    state = raw.get("state")
    return isinstance(state, str) and state.upper() == "DISMISSED"
