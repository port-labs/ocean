from datetime import datetime, UTC
from typing import Any

import pytest

from gitlab.helpers.merge_request_review import (
    GitlabMergeRequestApprovals,
    GitlabMergeRequestDiffVersion,
    MergeRequestChangeRequests,
    MergeRequestReviewSummary,
    ReviewStatus,
    head_pushed_at,
)

HEAD_SHA = "head"


def _at(minute: int) -> datetime:
    return datetime(2026, 9, 9, 18, minute, tzinfo=UTC)


def _system_note(note_id: int, body: str, minute: int, username: str) -> dict[str, Any]:
    return {
        "id": note_id,
        "body": body,
        "system": True,
        "created_at": _at(minute).isoformat().replace("+00:00", "Z"),
        "author": {"username": username},
    }


def _changes(note_id: int, minute: int, username: str = "dana") -> dict[str, Any]:
    return _system_note(note_id, "requested changes", minute, username)


def _approval(note_id: int, minute: int, username: str = "dana") -> dict[str, Any]:
    return _system_note(note_id, "approved this merge request", minute, username)


def _approvals(**fields: Any) -> GitlabMergeRequestApprovals:
    return GitlabMergeRequestApprovals.parse_obj(fields)


APPROVER = {"user": {"username": "dana"}, "approved_at": "2026-09-09T18:30:00Z"}


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        pytest.param(
            {"approved": True, "approvals_required": 1, "approved_by": [APPROVER]},
            ReviewStatus.APPROVED,
            id="ee-rules-satisfied",
        ),
        pytest.param(
            {"approved": False, "approvals_required": 2, "approved_by": [APPROVER]},
            ReviewStatus.REVIEW_REQUIRED,
            id="ee-rules-unmet",
        ),
        pytest.param(
            {"approved": True, "approvals_required": 0, "approved_by": []},
            ReviewStatus.NONE,
            id="ee-no-rules-no-approvals",
        ),
        pytest.param(
            {"approved": True, "approvals_required": 0, "approved_by": [APPROVER]},
            ReviewStatus.APPROVED,
            id="ee-no-rules-optional-approval",
        ),
        pytest.param(
            {"approved": True, "approved_by": [APPROVER]},
            ReviewStatus.APPROVED,
            id="ce-approved",
        ),
        pytest.param(
            {"approved": False, "approved_by": []},
            ReviewStatus.NONE,
            id="ce-not-approved",
        ),
    ],
)
def test_approvals_review_status(
    fields: dict[str, Any], expected: ReviewStatus
) -> None:
    assert _approvals(**fields).review_status == expected


def test_change_requests_track_latest_request_per_reviewer() -> None:
    requests = MergeRequestChangeRequests.from_notes(
        [
            _changes(1, 1, "dana"),
            _changes(2, 5, "omer"),
            _changes(3, 3, "dana"),
        ]
    )

    assert requests.last_requested_at == _at(5)
    assert sorted(requests.pending_requested_at) == [_at(3), _at(5)]


def test_change_requests_cleared_by_same_reviewer_approval_only() -> None:
    requests = MergeRequestChangeRequests.from_notes(
        [
            _changes(1, 1, "dana"),
            _changes(2, 2, "omer"),
            _approval(3, 4, "dana"),
        ]
    )

    assert requests.pending_requested_at == [_at(2)]
    assert requests.last_requested_at == _at(2)


def test_change_requests_ignore_approval_before_request() -> None:
    requests = MergeRequestChangeRequests.from_notes([_approval(1, 1), _changes(2, 2)])

    assert requests.pending_requested_at == [_at(2)]


def test_change_requests_sorted_by_created_at_not_input_order() -> None:
    requests = MergeRequestChangeRequests.from_notes([_approval(2, 4), _changes(1, 1)])

    assert requests.pending_requested_at == []
    assert requests.last_requested_at == _at(1)


def test_change_requests_ignore_non_system_and_untimed_notes() -> None:
    human = {**_changes(1, 1), "system": False}
    untimed = {**_changes(2, 2)}
    del untimed["created_at"]

    requests = MergeRequestChangeRequests.from_notes(
        [human, untimed, _system_note(3, "added 1 commit", 3, "dana")]
    )

    assert requests.last_requested_at is None
    assert requests.pending_requested_at == []


def test_unapproval_does_not_clear_change_request() -> None:
    requests = MergeRequestChangeRequests.from_notes(
        [
            _changes(1, 1),
            _system_note(2, "unapproved this merge request", 2, "dana"),
        ]
    )

    assert requests.pending_requested_at == [_at(1)]


def test_head_pushed_at_matches_head_sha() -> None:
    versions = [
        GitlabMergeRequestDiffVersion(head_commit_sha="old", created_at=_at(1)),
        GitlabMergeRequestDiffVersion(head_commit_sha=HEAD_SHA, created_at=_at(7)),
    ]

    assert head_pushed_at(versions, HEAD_SHA) == _at(7)
    assert head_pushed_at(versions, "missing") is None
    assert head_pushed_at(versions, None) is None


@pytest.mark.parametrize(
    ("notes", "approvals", "pushed_at", "expected"),
    [
        pytest.param(
            [_changes(1, 5)],
            _approvals(approved=True, approved_by=[APPROVER]),
            _at(2),
            ReviewStatus.CHANGES_REQUESTED,
            id="request-after-head-push-wins-over-approvals",
        ),
        pytest.param(
            [_changes(1, 1)],
            _approvals(approved=True, approved_by=[APPROVER]),
            _at(2),
            ReviewStatus.REVIEW_REQUIRED,
            id="push-after-request-resets-to-review-required",
        ),
        pytest.param(
            [_changes(1, 1)],
            None,
            None,
            ReviewStatus.CHANGES_REQUESTED,
            id="unknown-push-time-keeps-request",
        ),
        pytest.param(
            [_changes(1, 1), _approval(2, 3)],
            _approvals(approved=True, approvals_required=1, approved_by=[APPROVER]),
            None,
            ReviewStatus.APPROVED,
            id="request-cleared-by-approval",
        ),
        pytest.param(
            [],
            _approvals(approved=False, approvals_required=1),
            None,
            ReviewStatus.REVIEW_REQUIRED,
            id="no-requests-rules-unmet",
        ),
        pytest.param(
            [],
            _approvals(approved=True, approvals_required=0),
            None,
            ReviewStatus.NONE,
            id="no-requests-no-rules",
        ),
        pytest.param(
            [],
            None,
            None,
            ReviewStatus.UNKNOWN,
            id="approvals-unavailable",
        ),
    ],
)
def test_review_summary_status(
    notes: list[dict[str, Any]],
    approvals: GitlabMergeRequestApprovals | None,
    pushed_at: datetime | None,
    expected: ReviewStatus,
) -> None:
    summary = MergeRequestReviewSummary.build(
        MergeRequestChangeRequests.from_notes(notes), approvals, pushed_at
    )

    assert summary.review_status == expected


def test_review_summary_reports_last_changes_requested_at_even_after_push() -> None:
    summary = MergeRequestReviewSummary.build(
        MergeRequestChangeRequests.from_notes([_changes(1, 1), _changes(2, 3, "omer")]),
        None,
        _at(10),
    )

    assert summary.dict() == {
        "review_status": "review_required",
        "last_changes_requested_at": "2026-09-09T18:03:00+00:00",
    }


def test_review_summary_unknown_has_no_timestamp() -> None:
    assert MergeRequestReviewSummary(review_status=ReviewStatus.UNKNOWN).dict() == {
        "review_status": "unknown",
        "last_changes_requested_at": None,
    }


def test_change_requests_skip_timestamps_without_offset() -> None:
    naive = {**_changes(2, 2), "created_at": "2026-09-09T18:02:00"}

    requests = MergeRequestChangeRequests.from_notes([naive, _changes(3, 3)])

    assert requests.pending_requested_at == [_at(3)]
