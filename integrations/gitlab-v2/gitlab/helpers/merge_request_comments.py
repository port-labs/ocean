from typing import Any, Union
from collections.abc import Mapping

from pydantic.v1 import BaseModel, Extra

GITLAB_NOTEABLE_TYPE_MERGE_REQUEST = "MergeRequest"

NoteInput = Union["GitlabMergeRequestNote", Mapping[str, Any]]


class GitlabMergeRequestNote(BaseModel):
    """Minimal GitLab MR note shape (REST + Note Hook)."""

    id: int
    body: str | None = None
    note: str | None = None
    type: str | None = None
    system: bool | None = None
    url: str | None = None

    class Config:
        extra = Extra.allow

    @classmethod
    def from_mapping(cls, data: NoteInput) -> "GitlabMergeRequestNote":
        if isinstance(data, GitlabMergeRequestNote):
            return data
        return cls.parse_obj(dict(data))

    def resolved_body(self) -> str:
        if self.body is not None:
            return self.body
        return self.note or ""

    def has_non_empty_body(self) -> bool:
        return bool(str(self.resolved_body()).strip())

    def comment_type(self) -> str:
        return "review" if self.type == "DiffNote" else "comment"


def merge_request_note_body(note: NoteInput) -> str:
    """Return note text from REST ``body`` or webhook ``note`` field."""
    return GitlabMergeRequestNote.from_mapping(note).resolved_body()


def normalize_merge_request_note(
    note: NoteInput, merge_request: dict[str, Any]
) -> dict[str, Any]:
    """Normalize a GitLab note for itemsToParse under merge-request.__comments.

    Keeps raw GitLab note fields and adds only real transforms: ``__commentId``,
    ``__commentType``, and ``__url`` when the note has no ``url``. Webhook notes
    use ``note`` for the body; that is copied onto ``body`` when missing so
    mappings can always read ``.item.body``.
    """
    parsed = GitlabMergeRequestNote.from_mapping(note)
    body = parsed.resolved_body()
    merge_request_id = merge_request["id"]
    note_id = parsed.id
    normalized: dict[str, Any] = {
        **parsed.dict(exclude_none=True),
        "body": body,
        "__commentId": f"{merge_request_id}/{note_id}",
        "__commentType": parsed.comment_type(),
    }
    if not parsed.url:
        web_url = str(merge_request.get("web_url") or "")
        if web_url:
            normalized["__url"] = f"{web_url}#note_{note_id}"
    return normalized


def has_merge_request_note_body(note: NoteInput) -> bool:
    """Return True when the note has non-empty body or note text."""
    return GitlabMergeRequestNote.from_mapping(note).has_non_empty_body()
