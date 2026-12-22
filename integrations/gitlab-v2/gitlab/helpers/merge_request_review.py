from collections.abc import Iterable, Sequence
from datetime import datetime
from enum import StrEnum

from pydantic.v1 import BaseModel, Extra

from gitlab.helpers.merge_request_comments import (
    GitlabMergeRequestNote,
    NoteInput,
    ReviewState,
)


class ReviewStatus(StrEnum):
    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"
    REVIEW_REQUIRED = "review_required"
    NONE = "none"
    UNKNOWN = "unknown"


class GitlabApprover(BaseModel):
    approved_at: datetime | None = None

    class Config:
        extra = Extra.allow


class GitlabMergeRequestApprovals(BaseModel):
    """Response of ``GET /projects/:id/merge_requests/:iid/approvals``.

    Community Edition returns only ``approved`` and ``approved_by`` (``approved`` is
    true once anyone approved). Enterprise Edition, licensed or not, also returns
    ``approvals_required`` and sets ``approved`` when the approval rules are
    satisfied, which is also true when no rule applies and nobody approved.
    """

    approved: bool = False
    approvals_required: int | None = None
    approved_by: list[GitlabApprover] = []

    class Config:
        extra = Extra.allow

    @property
    def review_status(self) -> ReviewStatus:
        if self.approved:
            return ReviewStatus.APPROVED if self.approved_by else ReviewStatus.NONE
        if self.approvals_required is None:
            return ReviewStatus.NONE
        return ReviewStatus.REVIEW_REQUIRED


class GitlabMergeRequestDiffVersion(BaseModel):
    """Item of ``GET /projects/:id/merge_requests/:iid/versions``; one per push."""

    head_commit_sha: str
    created_at: datetime

    class Config:
        extra = Extra.allow


class MergeRequestChangeRequests(BaseModel):
    """Change requests from review-state system notes.

    A reviewer's request stays pending until that reviewer approves, which is the
    only way GitLab documents for clearing it besides removing or bypassing it.
    """

    last_requested_at: datetime | None = None
    pending_requested_at: list[datetime] = []

    @classmethod
    def from_notes(cls, raw_notes: Iterable[NoteInput]) -> "MergeRequestChangeRequests":
        parsed = (GitlabMergeRequestNote.from_mapping(raw) for raw in raw_notes)
        timed_notes = sorted(
            (
                note
                for note in parsed
                if note.system and note.created_at is not None
                # A timestamp without an offset can't be compared with the push time.
                and note.created_at.tzinfo is not None
            ),
            key=lambda note: note.created_at or datetime.min,
        )

        pending_by_reviewer: dict[str | None, datetime] = {}
        last_requested_at: datetime | None = None
        for note in timed_notes:
            if note.created_at is None:
                continue
            _, review_state = note.comment_type()
            reviewer = note.author.username if note.author else None
            if review_state == ReviewState.CHANGES_REQUESTED:
                pending_by_reviewer[reviewer] = note.created_at
                last_requested_at = note.created_at
            elif review_state == ReviewState.APPROVED:
                pending_by_reviewer.pop(reviewer, None)

        return cls(
            last_requested_at=last_requested_at,
            pending_requested_at=list(pending_by_reviewer.values()),
        )

    def has_pending_after(self, head_pushed_at: datetime | None) -> bool:
        """Whether a pending request is newer than the head commit push.

        Without a head push time every pending request counts, so a failed lookup
        never hides a request for changes.
        """
        return any(
            head_pushed_at is None or requested_at > head_pushed_at
            for requested_at in self.pending_requested_at
        )


def head_pushed_at(
    versions: Sequence[GitlabMergeRequestDiffVersion], head_sha: str | None
) -> datetime | None:
    if not head_sha:
        return None
    return next(
        (
            version.created_at
            for version in versions
            if version.head_commit_sha == head_sha
        ),
        None,
    )


class MergeRequestReviewSummary(BaseModel):
    review_status: ReviewStatus
    last_changes_requested_at: str | None = None

    class Config:
        use_enum_values = True

    @classmethod
    def build(
        cls,
        change_requests: MergeRequestChangeRequests,
        approvals: GitlabMergeRequestApprovals | None,
        head_pushed_at_time: datetime | None,
    ) -> "MergeRequestReviewSummary":
        """Review status relative to the head commit.

        A pending request for changes newer than the head push wins; one older than
        it means the author pushed since, so the review is required again.
        Otherwise the approvals decide.
        """
        if change_requests.has_pending_after(head_pushed_at_time):
            status = ReviewStatus.CHANGES_REQUESTED
        elif change_requests.pending_requested_at:
            status = ReviewStatus.REVIEW_REQUIRED
        elif approvals is not None:
            status = approvals.review_status
        else:
            status = ReviewStatus.UNKNOWN

        return cls(
            review_status=status,
            last_changes_requested_at=(
                change_requests.last_requested_at.isoformat()
                if change_requests.last_requested_at
                else None
            ),
        )
