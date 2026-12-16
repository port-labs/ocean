from enum import StrEnum
from typing import Any, Union
from collections.abc import Collection, Mapping

from pydantic.v1 import BaseModel, Extra

from gitlab.helpers.utils import is_bot_member

GITLAB_NOTEABLE_TYPE_MERGE_REQUEST = "MergeRequest"


class CommentType(StrEnum):
    COMMENT = "comment"
    REVIEW_COMMENT = "review_comment"
    REVIEW = "review"


class AuthorRole(StrEnum):
    AGENT = "agent"
    BOT = "bot"
    HUMAN = "human"
    UNKNOWN = "unknown"


class ReviewState(StrEnum):
    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"
    COMMENTED = "commented"


class GitlabNoteType(StrEnum):
    DIFF_NOTE = "DiffNote"


class GitlabUserType(StrEnum):
    PROJECT_BOT = "project_bot"
    SERVICE_ACCOUNT = "service_account"


class GitlabSystemReviewBody(StrEnum):
    APPROVED = "approved this merge request"
    CHANGES_REQUESTED = "requested changes"
    COMMENTED = "commented on this merge request"


_SYSTEM_REVIEW_STATE_BY_BODY: dict[str, ReviewState] = {
    GitlabSystemReviewBody.APPROVED: ReviewState.APPROVED,
    GitlabSystemReviewBody.CHANGES_REQUESTED: ReviewState.CHANGES_REQUESTED,
    GitlabSystemReviewBody.COMMENTED: ReviewState.COMMENTED,
}

NoteInput = Union["GitlabMergeRequestNote", Mapping[str, Any]]


class GitlabMergeRequestNoteAuthor(BaseModel):
    """GitLab user object embedded on a merge request note."""

    username: str | None = None
    name: str | None = None
    bot: bool | None = None
    user_type: str | None = None

    class Config:
        extra = Extra.allow

    def author_role(
        self, *, coding_agent_usernames: Collection[str] = ()
    ) -> AuthorRole:
        member = {
            "bot": self.bot,
            "username": self.username,
        }
        if is_bot_member(member) or (
            self.user_type is not None and self.user_type in GitlabUserType
        ):
            return AuthorRole.BOT
        if self.username is not None and self.username.lower() in {
            name.lower() for name in coding_agent_usernames
        }:
            return AuthorRole.AGENT
        if self.username or self.name:
            return AuthorRole.HUMAN
        return AuthorRole.UNKNOWN


class GitlabMergeRequestNotePosition(BaseModel):
    """DiffNote position (inline comment anchor)."""

    new_path: str | None = None
    old_path: str | None = None
    head_sha: str | None = None
    commit_sha: str | None = None

    class Config:
        extra = Extra.allow


class GitlabMergeRequestNote(BaseModel):
    """Minimal GitLab MR note shape (REST + Note Hook)."""

    id: int
    body: str | None = None
    note: str | None = None
    type: str | None = None
    system: bool | None = None
    url: str | None = None
    author: GitlabMergeRequestNoteAuthor | None = None
    position: GitlabMergeRequestNotePosition | None = None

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

    def comment_type(self) -> CommentType:
        if self.type == GitlabNoteType.DIFF_NOTE:
            return CommentType.REVIEW_COMMENT
        if (
            self.system
            and _SYSTEM_REVIEW_STATE_BY_BODY.get(self.resolved_body().strip())
            is not None
        ):
            return CommentType.REVIEW
        return CommentType.COMMENT


def _inline_diff_metadata(
    note: GitlabMergeRequestNote,
) -> tuple[str | None, str | None]:
    position = note.position
    if position is None:
        return None, None
    path = position.new_path or position.old_path
    commit_sha = position.head_sha or position.commit_sha
    return path or None, commit_sha or None


def normalize_merge_request_note(
    note: NoteInput,
    merge_request: dict[str, Any],
    *,
    coding_agent_usernames: Collection[str] = (),
) -> dict[str, Any]:
    """Normalize a GitLab note for itemsToParse under merge-request.__comments.

    Keeps raw GitLab note fields and adds factory-oriented fields: ``__commentId``,
    ``__commentType`` (``comment``, ``review_comment``, or ``review``),
    ``__reviewState`` on approval / change-request system notes, ``__authorRole``,
    inline ``path`` / ``commit_sha`` from DiffNote positions, and ``__url`` when
    the note has no ``url``. Webhook notes use ``note`` for the body; that is
    copied onto ``body`` when missing so mappings can always read ``.item.body``.
    """
    parsed = GitlabMergeRequestNote.from_mapping(note)
    body = parsed.resolved_body()
    comment_type = parsed.comment_type()
    normalized: dict[str, Any] = {
        **parsed.dict(exclude_none=True),
        "body": body,
        "__commentId": f"{merge_request['id']}/{parsed.id}",
        "__commentType": comment_type,
        "__authorRole": (
            parsed.author.author_role(coding_agent_usernames=coding_agent_usernames)
            if parsed.author is not None
            else AuthorRole.UNKNOWN
        ),
    }
    if comment_type == CommentType.REVIEW:
        review_state = _SYSTEM_REVIEW_STATE_BY_BODY.get(body.strip())
        if review_state is not None:
            normalized["__reviewState"] = review_state
    if comment_type == CommentType.REVIEW_COMMENT:
        path, commit_sha = _inline_diff_metadata(parsed)
        if path is not None:
            normalized["path"] = path
        if commit_sha is not None:
            normalized["commit_sha"] = commit_sha
    if not parsed.url:
        web_url = str(merge_request.get("web_url") or "")
        if web_url:
            normalized["__url"] = f"{web_url}#note_{parsed.id}"
    return normalized


def has_merge_request_note_body(note: NoteInput) -> bool:
    """Return True when the note has non-empty body or note text."""
    return GitlabMergeRequestNote.from_mapping(note).has_non_empty_body()


def should_include_merge_request_note_in_comments(note: NoteInput) -> bool:
    """Return True when a note should appear under merge-request ``__comments``.

    Human and DiffNotes are included when they have body text. System notes are
    included only when they encode review state (approval, changes requested, or
    review comment), so activity notes like \"added 1 commit\" stay in ``__notes``
    only.
    """
    parsed = GitlabMergeRequestNote.from_mapping(note)
    if not parsed.has_non_empty_body():
        return False
    if parsed.system:
        return (
            _SYSTEM_REVIEW_STATE_BY_BODY.get(parsed.resolved_body().strip())
            is not None
        )
    return True
