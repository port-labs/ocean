from typing import Any

import pytest

from gitlab.helpers.merge_request_commits import (
    co_author_emails_for_commit,
    normalize_merge_request_commit,
    parse_co_author_emails,
)

SAMPLE_COMMIT: dict[str, Any] = {
    "id": "ed899a2f4b66b03a9efa0272f6a46bb0d60988e5",
    "author_name": "Example User",
    "author_email": "41898282+example_user@users.noreply.gitlab.com",
    "authored_date": "2012-06-27T05:51:39.001+00:00",
    "message": "Replace sanitize with sanitize_token",
    "parent_ids": ["4a7f4297276cc273be148adf8840f7e69ee7a80"],
}

MERGE_COMMIT = {
    **SAMPLE_COMMIT,
    "id": "merge123",
    "parent_ids": ["aaaa", "bbbb"],
    "message": (
        "Merge branch 'feature'\n\n"
        "Co-authored-by: Teammate <teammate@example.com>\n"
        "Co-authored-by: Other <OTHER@example.com>\n"
    ),
}

BOT_COMMIT = {
    **SAMPLE_COMMIT,
    "id": "bot123",
    "author_name": "project_42_bot_abc123",
    "author_email": "project_42_bot_abc123@users.noreply.gitlab.com",
}

AGENT_COMMIT = {
    **SAMPLE_COMMIT,
    "id": "agent123",
    "author_name": "cursoragent",
    "author_email": "cursoragent@users.noreply.gitlab.com",
}


def test_co_author_emails_prefers_gitlab_trailers_over_message() -> None:
    assert co_author_emails_for_commit(
        message="Co-authored-by: Ignore <ignore@example.com>\n",
        extended_trailers={
            "Co-authored-by": [
                "Teammate <teammate@example.com>",
                "Other <OTHER@example.com>",
            ]
        },
    ) == ["teammate@example.com", "other@example.com"]


def test_co_author_emails_falls_back_to_message_without_trailers() -> None:
    assert co_author_emails_for_commit(
        message="Co-authored-by: A <alice@example.com>\n",
        trailers={},
        extended_trailers={},
    ) == ["alice@example.com"]


def test_parse_co_author_emails_deduplicates_and_lowercases() -> None:
    message = (
        "feat: thing\n\n"
        "Co-authored-by: A <Alice@Example.com>\n"
        "Co-authored-by: B <bob@example.com>\n"
        "Co-authored-by: A <alice@example.com>\n"
    )
    assert parse_co_author_emails(message) == ["alice@example.com", "bob@example.com"]


def test_normalize_merge_request_commit_shape() -> None:
    normalized = normalize_merge_request_commit(SAMPLE_COMMIT)
    assert normalized == {
        "sha": SAMPLE_COMMIT["id"],
        "authored_at": SAMPLE_COMMIT["authored_date"],
        "author_name": "Example User",
        "author_email": SAMPLE_COMMIT["author_email"],
        "author_login": "example_user",
        "author_role": "human",
        "co_author_emails": [],
        "is_merge": False,
    }


def test_normalize_merge_request_commit_merge_and_co_authors() -> None:
    normalized = normalize_merge_request_commit(MERGE_COMMIT)
    assert normalized["is_merge"] is True
    assert normalized["co_author_emails"] == [
        "teammate@example.com",
        "other@example.com",
    ]
    assert normalized["author_role"] == "human"


@pytest.mark.parametrize(
    ("commit", "expected_role", "coding_agent_logins"),
    [
        (BOT_COMMIT, "bot", frozenset()),
        (AGENT_COMMIT, "agent", frozenset({"cursoragent"})),
        (
            {**SAMPLE_COMMIT, "author_email": "user@example.com"},
            "human",
            frozenset(),
        ),
        (
            {
                **SAMPLE_COMMIT,
                "author_name": None,
                "author_email": None,
            },
            "unknown",
            frozenset(),
        ),
    ],
)
def test_normalize_merge_request_commit_author_role(
    commit: dict[str, Any],
    expected_role: str,
    coding_agent_logins: frozenset[str],
) -> None:
    normalized = normalize_merge_request_commit(
        commit, coding_agent_logins=coding_agent_logins
    )
    assert normalized["author_role"] == expected_role


def test_co_authors_do_not_change_author_role() -> None:
    commit = {
        **AGENT_COMMIT,
        "message": "Co-authored-by: Human <human@example.com>\n",
    }
    normalized = normalize_merge_request_commit(
        commit, coding_agent_logins=frozenset({"cursoragent"})
    )
    assert normalized["author_role"] == "agent"
    assert normalized["co_author_emails"] == ["human@example.com"]


def test_optional_nested_author_metadata() -> None:
    commit = {
        **SAMPLE_COMMIT,
        "author": {
            "username": "nested_user",
            "bot": True,
            "user_type": "project_bot",
        },
    }
    normalized = normalize_merge_request_commit(commit)
    assert normalized["author_login"] == "nested_user"
    assert normalized["author_role"] == "bot"
