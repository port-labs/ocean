import json
from datetime import datetime, timedelta, UTC
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from gitlab.clients.gitlab_client import GitLabClient
from gitlab.helpers.merge_request_comments import (
    GitlabMergeRequestNote,
    normalize_merge_request_note,
    should_include_merge_request_note_in_comments,
)
from gitlab.helpers.utils import ObjectKind
from gitlab.webhook.webhook_processors.merge_request_comment_webhook_processor import (
    MergeRequestCommentWebhookProcessor,
)
from integration import (
    GitlabMergeRequestResourceConfig,
    GitlabMergeRequestSelector,
)
from port_ocean.core.handlers.port_app_config.models import (
    EntityMapping,
    MappingsConfig,
    PortResourceConfig,
)

NOW = datetime.now(UTC)

NO_CODING_AGENT_LOGINS: frozenset[str] = frozenset()


def _parsed_note(note: dict[str, Any]) -> GitlabMergeRequestNote:
    return GitlabMergeRequestNote.from_mapping(note)


MERGE_REQUEST = {
    "id": 99,
    "iid": 1,
    "project_id": 5,
    "state": "opened",
    "updated_at": NOW.isoformat().replace("+00:00", "Z"),
    "web_url": "https://gitlab.example.com/group/project/-/merge_requests/1",
}

OLD_MERGE_REQUEST = {
    **MERGE_REQUEST,
    "updated_at": (NOW - timedelta(days=45)).isoformat().replace("+00:00", "Z"),
}

NOTE = {
    "id": 302,
    "body": "Please split this change.",
    "author": {"username": "reviewer"},
    "created_at": "2026-10-01T00:00:00.000Z",
    "updated_at": "2026-10-01T01:00:00.000Z",
    "system": False,
    "type": None,
}

DIFF_NOTE = {
    **NOTE,
    "id": 303,
    "type": "DiffNote",
    "body": "Rename this variable.",
    "position": {
        "new_path": "src/main.py",
        "head_sha": "abc123def456",
    },
}

LEGACY_DIFF_NOTE = {
    **DIFF_NOTE,
    "id": 310,
    "type": "LegacyDiffNote",
}

APPROVAL_NOTE = {
    **NOTE,
    "id": 306,
    "system": True,
    "body": "approved this merge request",
    "author": {"username": "reviewer", "bot": False},
}

CHANGES_REQUESTED_NOTE = {
    **NOTE,
    "id": 307,
    "system": True,
    "body": "requested changes",
    "author": {"username": "reviewer", "bot": False},
}

REVIEW_SUBMITTED_NOTE = {
    **NOTE,
    "id": 311,
    "system": True,
    "body": "left review comments",
    "author": {"username": "reviewer", "bot": False},
}

UNAPPROVAL_NOTE = {
    **NOTE,
    "id": 312,
    "system": True,
    "body": "unapproved this merge request",
    "author": {"username": "reviewer", "bot": False},
}

BOT_NOTE = {
    **NOTE,
    "id": 308,
    "author": {"username": "ci-bot", "bot": True},
}

AGENT_NOTE = {
    **NOTE,
    "id": 309,
    "author": {"username": "cursoragent", "bot": False},
    "body": "Applied the fix.",
}

SYSTEM_NOTE = {**NOTE, "id": 304, "system": True, "body": "changed the description"}


def test_resolved_body_prefers_body_then_note() -> None:
    assert GitlabMergeRequestNote.from_mapping(NOTE).resolved_body() == (
        "Please split this change."
    )
    assert (
        GitlabMergeRequestNote.from_mapping(
            {**NOTE, "body": None, "note": "From webhook"}
        ).resolved_body()
        == "From webhook"
    )


def test_normalize_discussion_and_diff_notes() -> None:
    discussion = normalize_merge_request_note(
        _parsed_note(NOTE), MERGE_REQUEST, coding_agent_logins=NO_CODING_AGENT_LOGINS
    )
    review = normalize_merge_request_note(
        _parsed_note(DIFF_NOTE),
        MERGE_REQUEST,
        coding_agent_logins=NO_CODING_AGENT_LOGINS,
    )
    assert discussion["__commentId"] == "99/302"
    assert discussion["__commentType"] == "comment"
    assert discussion["body"] == "Please split this change."
    assert discussion["author"]["username"] == "reviewer"
    assert discussion["created_at"] == "2026-10-01T00:00:00+00:00"
    assert discussion["__url"].endswith("#note_302")
    # Raw kind examples are posted to Port with plain json.dumps.
    json.dumps([discussion, review])
    assert "url" not in discussion
    assert "__body" not in discussion
    assert "__author" not in discussion
    assert "__createdAt" not in discussion
    assert "__updatedAt" not in discussion
    assert "__mergeRequestId" not in discussion
    assert review["__commentType"] == "review_comment"
    assert review["body"] == "Rename this variable."
    assert review["path"] == "src/main.py"
    assert review["commit_sha"] == "abc123def456"
    assert review["__authorRole"] == "human"


def test_normalize_legacy_diff_note_as_review_comment() -> None:
    normalized = normalize_merge_request_note(
        _parsed_note(LEGACY_DIFF_NOTE),
        MERGE_REQUEST,
        coding_agent_logins=NO_CODING_AGENT_LOGINS,
    )
    assert normalized["__commentType"] == "review_comment"
    assert normalized["path"] == "src/main.py"
    assert normalized["commit_sha"] == "abc123def456"


def test_normalize_uses_webhook_note_field() -> None:
    webhook_note = {
        "id": 305,
        "note": "From webhook payload",
        "author": {"name": "alice"},
        "created_at": "2026-10-01T00:00:00.000Z",
        "system": False,
        "type": None,
        "url": "https://gitlab.example.com/group/project/-/merge_requests/1#note_305",
    }
    normalized = normalize_merge_request_note(
        _parsed_note(webhook_note),
        MERGE_REQUEST,
        coding_agent_logins=NO_CODING_AGENT_LOGINS,
    )
    assert normalized["body"] == "From webhook payload"
    assert normalized["author"]["name"] == "alice"
    assert normalized["url"].endswith("#note_305")
    assert "__url" not in normalized
    assert "__body" not in normalized
    assert "__author" not in normalized


def test_normalize_system_approval_and_changes_requested() -> None:
    approval = normalize_merge_request_note(
        _parsed_note(APPROVAL_NOTE),
        MERGE_REQUEST,
        coding_agent_logins=NO_CODING_AGENT_LOGINS,
    )
    assert approval["__commentType"] == "review"
    assert approval["__reviewState"] == "approved"
    assert approval["__authorRole"] == "human"

    changes = normalize_merge_request_note(
        _parsed_note(CHANGES_REQUESTED_NOTE),
        MERGE_REQUEST,
        coding_agent_logins=NO_CODING_AGENT_LOGINS,
    )
    assert changes["__commentType"] == "review"
    assert changes["__reviewState"] == "changes_requested"

    submitted = normalize_merge_request_note(
        _parsed_note(REVIEW_SUBMITTED_NOTE),
        MERGE_REQUEST,
        coding_agent_logins=NO_CODING_AGENT_LOGINS,
    )
    assert submitted["__commentType"] == "review"
    assert submitted["__reviewState"] == "commented"

    unapproved = normalize_merge_request_note(
        _parsed_note(UNAPPROVAL_NOTE),
        MERGE_REQUEST,
        coding_agent_logins=NO_CODING_AGENT_LOGINS,
    )
    assert unapproved["__commentType"] == "review"
    assert unapproved["__reviewState"] == "unapproved"


@pytest.mark.parametrize(
    ("note", "expected_role", "coding_agent_usernames"),
    [
        (BOT_NOTE, "bot", ()),
        (AGENT_NOTE, "agent", ("cursoragent",)),
        (AGENT_NOTE, "agent", ("CursorAgent",)),
        ({**NOTE, "author": {"username": "alice"}}, "human", ()),
        ({**NOTE, "id": 310, "author": None}, "unknown", ()),
    ],
)
def test_merge_request_note_author_role(
    note: dict[str, Any],
    expected_role: str,
    coding_agent_usernames: tuple[str, ...],
) -> None:
    normalized = normalize_merge_request_note(
        _parsed_note(note),
        MERGE_REQUEST,
        coding_agent_logins=frozenset(name.lower() for name in coding_agent_usernames),
    )
    assert normalized["__authorRole"] == expected_role


@pytest.mark.parametrize(
    ("note", "expected"),
    [
        (NOTE, True),
        (DIFF_NOTE, True),
        (APPROVAL_NOTE, True),
        (CHANGES_REQUESTED_NOTE, True),
        (REVIEW_SUBMITTED_NOTE, True),
        (UNAPPROVAL_NOTE, True),
        (SYSTEM_NOTE, False),
        ({**NOTE, "body": "  "}, False),
        ({**NOTE, "body": None, "note": ""}, False),
    ],
)
def test_should_include_merge_request_note_in_comments(
    note: dict[str, Any],
    expected: bool,
) -> None:
    assert should_include_merge_request_note_in_comments(_parsed_note(note)) is expected


@pytest.mark.asyncio
async def test_enrichment_keeps_review_system_notes_not_activity_system_notes() -> None:
    client = GitLabClient.__new__(GitLabClient)
    client.get_merge_request_notes = AsyncMock(  # type: ignore[method-assign]
        return_value=[
            NOTE,
            DIFF_NOTE,
            SYSTEM_NOTE,
            APPROVAL_NOTE,
            REVIEW_SUBMITTED_NOTE,
        ]
    )
    result = await client.enrich_merge_requests(
        [MERGE_REQUEST.copy()],
        selector=GitlabMergeRequestSelector.parse_obj(
            {"query": "true", "enrichWithReviewDiscussion": True}
        ),
        max_concurrent=1,
    )
    comments = result[0]["__comments"]
    assert [comment["__commentId"] for comment in comments] == [
        "99/302",
        "99/303",
        "99/306",
        "99/311",
    ]
    assert comments[0]["__commentType"] == "comment"
    assert comments[1]["__commentType"] == "review_comment"
    assert comments[2]["__reviewState"] == "approved"
    assert comments[3]["__reviewState"] == "commented"
    assert len(result[0]["__notes"]) == 5
    client.get_merge_request_notes.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "merge_request",
    [
        OLD_MERGE_REQUEST,
        {**MERGE_REQUEST, "updated_at": None},
        {k: v for k, v in MERGE_REQUEST.items() if k != "updated_at"},
        {**MERGE_REQUEST, "updated_at": "not-a-date"},
    ],
)
async def test_comments_load_for_old_missing_or_unparseable_updated_at(
    merge_request: dict[str, Any],
) -> None:
    client = GitLabClient.__new__(GitLabClient)
    client.get_merge_request_notes = AsyncMock(  # type: ignore[method-assign]
        return_value=[NOTE]
    )
    result = await client.enrich_merge_requests(
        [merge_request.copy()],
        selector=GitlabMergeRequestSelector.parse_obj(
            {"query": "true", "enrichWithReviewDiscussion": True}
        ),
        max_concurrent=1,
    )
    assert result[0]["__comments"][0]["__commentId"] == "99/302"
    client.get_merge_request_notes.assert_awaited_once()


def _processor() -> MergeRequestCommentWebhookProcessor:
    return MergeRequestCommentWebhookProcessor(event=MagicMock())


def _config(
    *, enrich_with_review_discussion: bool = True
) -> GitlabMergeRequestResourceConfig:
    return GitlabMergeRequestResourceConfig(
        kind="merge-request",
        selector=GitlabMergeRequestSelector.parse_obj(
            {
                "query": "true",
                "states": ["opened"],
                "enrichWithReviewDiscussion": enrich_with_review_discussion,
            }
        ),
        port=PortResourceConfig(
            entity=MappingsConfig(
                mappings=EntityMapping(
                    identifier=".id | tostring",
                    title=".title",
                    blueprint='"gitlabMergeRequest"',
                    properties={},
                )
            )
        ),
    )


def _payload(**overrides: Any) -> dict[str, Any]:
    payload = {
        "object_kind": "note",
        "object_attributes": {
            "id": 302,
            "note": "Please split this change.",
            "noteable_type": "MergeRequest",
            "created_at": "2026-10-01T00:00:00.000Z",
            "updated_at": "2026-10-01T00:00:00.000Z",
            "system": False,
            "type": None,
            "url": "https://gitlab.example.com/group/project/-/merge_requests/1#note_302",
        },
        "merge_request": MERGE_REQUEST.copy(),
        "user": {"username": "reviewer"},
        "project": {"id": 5},
    }
    payload.update(overrides)
    return payload


@pytest.mark.asyncio
async def test_webhook_returns_merge_request_kind_with_comments() -> None:
    processor = _processor()
    event = MagicMock()
    event.headers = {"x-gitlab-event": "Note Hook"}
    event.payload = _payload()
    assert await processor.should_process_event(event) is True
    assert await processor.get_matching_kinds(event) == [ObjectKind.MERGE_REQUEST]

    fetched_mr = MERGE_REQUEST.copy()
    processor._gitlab_webhook_client = MagicMock()
    processor._gitlab_webhook_client.get_merge_request = AsyncMock(
        return_value={**fetched_mr, "__comments": [{"__commentId": "99/302"}]}
    )

    result = await processor.handle_event(
        _payload(), _config(enrich_with_review_discussion=True)
    )
    assert result.updated_raw_results[0]["__comments"][0]["__commentId"] == "99/302"
    assert result.deleted_raw_results == []
    processor._gitlab_webhook_client.get_merge_request.assert_awaited_once()
    assert (
        processor._gitlab_webhook_client.get_merge_request.await_args.kwargs[
            "selector"
        ].enrich_with_review_discussion
        is True
    )


@pytest.mark.asyncio
async def test_webhook_noops_when_review_discussion_false() -> None:
    processor = _processor()
    processor._gitlab_webhook_client = MagicMock()
    processor._gitlab_webhook_client.get_merge_request = AsyncMock()

    result = await processor.handle_event(
        _payload(), _config(enrich_with_review_discussion=False)
    )
    assert result.updated_raw_results == []
    assert result.deleted_raw_results == []
    processor._gitlab_webhook_client.get_merge_request.assert_not_called()


@pytest.mark.asyncio
async def test_webhook_non_review_system_note_refetches_merge_request() -> None:
    processor = _processor()
    event = MagicMock()
    event.headers = {"x-gitlab-event": "Note Hook"}
    system_payload = _payload(
        object_attributes={
            "id": 304,
            "note": "changed the description",
            "noteable_type": "MergeRequest",
            "created_at": "2026-10-01T00:00:00.000Z",
            "updated_at": "2026-10-01T00:00:00.000Z",
            "system": True,
            "type": None,
            "url": (
                "https://gitlab.example.com/group/project/-/merge_requests/1#note_304"
            ),
        }
    )
    event.payload = system_payload
    assert await processor.should_process_event(event) is True

    fetched_mr = MERGE_REQUEST.copy()
    processor._gitlab_webhook_client = MagicMock()
    processor._gitlab_webhook_client.get_merge_request = AsyncMock(
        return_value={**fetched_mr, "__comments": [], "__notes": [SYSTEM_NOTE]}
    )

    result = await processor.handle_event(
        system_payload, _config(enrich_with_review_discussion=True)
    )
    assert result.updated_raw_results[0]["__comments"] == []
    assert result.updated_raw_results[0]["__notes"] == [SYSTEM_NOTE]
    assert result.deleted_raw_results == []
    processor._gitlab_webhook_client.get_merge_request.assert_awaited_once()
    assert (
        processor._gitlab_webhook_client.get_merge_request.await_args.kwargs[
            "selector"
        ].enrich_with_review_discussion
        is True
    )


@pytest.mark.asyncio
async def test_webhook_approval_system_note_refetch_includes_review_state() -> None:
    processor = _processor()
    event = MagicMock()
    event.headers = {"x-gitlab-event": "Note Hook"}
    approval_payload = _payload(
        object_attributes={
            "id": 306,
            "note": "approved this merge request",
            "noteable_type": "MergeRequest",
            "created_at": "2026-10-01T00:00:00.000Z",
            "updated_at": "2026-10-01T00:00:00.000Z",
            "system": True,
            "type": None,
            "url": (
                "https://gitlab.example.com/group/project/-/merge_requests/1#note_306"
            ),
        }
    )
    event.payload = approval_payload
    assert await processor.should_process_event(event) is True

    approval_comment = normalize_merge_request_note(
        _parsed_note(APPROVAL_NOTE),
        MERGE_REQUEST,
        coding_agent_logins=NO_CODING_AGENT_LOGINS,
    )
    fetched_mr = MERGE_REQUEST.copy()
    processor._gitlab_webhook_client = MagicMock()
    processor._gitlab_webhook_client.get_merge_request = AsyncMock(
        return_value={**fetched_mr, "__comments": [approval_comment]}
    )

    result = await processor.handle_event(
        approval_payload, _config(enrich_with_review_discussion=True)
    )
    comment = result.updated_raw_results[0]["__comments"][0]
    assert comment["__commentId"] == "99/306"
    assert comment["system"] is True
    assert comment["__commentType"] == "review"
    assert comment["__reviewState"] == "approved"
    assert result.deleted_raw_results == []
    processor._gitlab_webhook_client.get_merge_request.assert_awaited_once()


@pytest.mark.asyncio
async def test_webhook_deletes_when_state_not_in_selector() -> None:
    processor = _processor()
    processor._gitlab_webhook_client = MagicMock()
    processor._gitlab_webhook_client.get_merge_request = AsyncMock()

    payload = _payload(
        merge_request={**MERGE_REQUEST, "state": "merged"},
    )
    result = await processor.handle_event(
        payload, _config(enrich_with_review_discussion=True)
    )

    assert not result.updated_raw_results
    assert result.deleted_raw_results == [payload["merge_request"]]
    processor._gitlab_webhook_client.get_merge_request.assert_not_called()


@pytest.mark.asyncio
async def test_webhook_skips_when_project_or_mr_iid_missing() -> None:
    processor = _processor()
    processor._gitlab_webhook_client = MagicMock()
    processor._gitlab_webhook_client.get_merge_request = AsyncMock()

    missing_iid = _payload()
    missing_iid["merge_request"] = {
        k: v for k, v in MERGE_REQUEST.items() if k != "iid"
    }
    result = await processor.handle_event(
        missing_iid, _config(enrich_with_review_discussion=True)
    )
    assert result.updated_raw_results == []
    assert result.deleted_raw_results == []
    processor._gitlab_webhook_client.get_merge_request.assert_not_called()

    bad_shape = _payload(project="not-a-dict")
    result = await processor.handle_event(
        bad_shape, _config(enrich_with_review_discussion=True)
    )
    assert result.updated_raw_results == []
    processor._gitlab_webhook_client.get_merge_request.assert_not_called()


@pytest.mark.asyncio
async def test_webhook_ignores_issue_notes() -> None:
    processor = _processor()
    issue_event = MagicMock()
    issue_event.headers = {"x-gitlab-event": "Note Hook"}
    issue_event.payload = _payload()
    issue_event.payload["object_attributes"]["noteable_type"] = "Issue"
    assert await processor.should_process_event(issue_event) is False
