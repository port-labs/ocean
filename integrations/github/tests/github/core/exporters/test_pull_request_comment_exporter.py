from datetime import datetime, timedelta, timezone
from typing import Any, AsyncGenerator
from unittest.mock import patch

import pytest

from github.clients.http.rest_client import GithubRestClient
from github.core.exporters.pull_request_exporter.graphql_comment_mapping import (
    pull_request_comments_from_graphql_node,
)
from github.core.exporters.pull_request_exporter.utils import (
    _normalize_pull_request_comment,
    attach_comments_to_pull_request,
    enrich_pull_requests_with_comments,
)


def _async_batches(
    *batches: list[dict[str, Any]],
) -> AsyncGenerator[list[dict[str, Any]], None]:
    async def generator() -> AsyncGenerator[list[dict[str, Any]], None]:
        for batch in batches:
            yield batch

    return generator()


CONVERSATION = {
    "id": 11,
    "body": "Please add a test",
    "html_url": "https://github.com/test-org/repo1/pull/7#issuecomment-11",
    "created_at": "2026-10-01T00:00:00Z",
    "updated_at": "2026-10-02T00:00:00Z",
    "user": {"login": "reviewer"},
}
INLINE = {
    "id": 22,
    "body": "Rename this",
    "html_url": "https://github.com/test-org/repo1/pull/7#discussion_r22",
    "created_at": "2026-10-01T01:00:00Z",
    "updated_at": "2026-10-01T01:00:00Z",
    "user": {"login": "reviewer"},
}
REVIEW = {
    "id": 33,
    "body": "Changes requested",
    "html_url": "https://github.com/test-org/repo1/pull/7#pullrequestreview-33",
    "submitted_at": "2026-10-01T02:00:00Z",
    "user": {"login": "reviewer"},
}
EMPTY_REVIEW = {"id": 34, "body": "  ", "user": {"login": "reviewer"}}


def _recent_updated_at() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _old_updated_at(days: int = 60) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


def _mock_paginated_for_pr_7(
    url: str, params: dict[str, Any] | None = None
) -> AsyncGenerator[list[dict[str, Any]], None]:
    if url.endswith("/issues/7/comments"):
        return _async_batches([CONVERSATION])
    if url.endswith("/pulls/7/comments"):
        return _async_batches([INLINE])
    if url.endswith("/pulls/7/reviews"):
        return _async_batches([REVIEW, EMPTY_REVIEW])
    raise AssertionError(url)


@pytest.mark.asyncio
class TestPullRequestCommentExporter:
    async def test_attach_comments_to_one_pr_yields_all_comment_types(
        self, rest_client: GithubRestClient
    ) -> None:
        pull_request = {
            "id": 700,
            "number": 7,
            "__repository": "repo1",
        }
        with patch.object(
            rest_client, "send_paginated_request", side_effect=_mock_paginated_for_pr_7
        ):
            enriched = await attach_comments_to_pull_request(
                rest_client, pull_request, organization="test-org"
            )

        assert [comment["__commentId"] for comment in enriched["__comments"]] == [
            "repo1/7/comment/11",
            "repo1/7/review/22",
            "repo1/7/review-summary/33",
            "repo1/7/review-summary/34",
        ]
        assert enriched["__comments"][2]["submitted_at"] == "2026-10-01T02:00:00Z"
        assert "created_at" not in enriched["__comments"][2]
        assert enriched["__comments"][2]["body"] == "Changes requested"

    async def test_attach_comments_includes_every_type_and_empty_review(
        self, rest_client: GithubRestClient
    ) -> None:
        pull_request = {
            "id": 700,
            "number": 7,
            "updated_at": _recent_updated_at(),
            "__repository": "repo1",
            "__organization": "test-org",
        }

        with patch.object(
            rest_client, "send_paginated_request", side_effect=_mock_paginated_for_pr_7
        ) as mock_request:
            enriched = await enrich_pull_requests_with_comments(
                rest_client,
                [pull_request],
                organization="test-org",
            )

        assert mock_request.call_count == 3
        assert "__comments" in enriched[0]
        assert [c["__commentId"] for c in enriched[0]["__comments"]] == [
            "repo1/7/comment/11",
            "repo1/7/review/22",
            "repo1/7/review-summary/33",
            "repo1/7/review-summary/34",
        ]

    async def test_attach_comments_fetches_when_pr_updated_at_is_old(
        self, rest_client: GithubRestClient
    ) -> None:
        pull_request = {
            "id": 700,
            "number": 7,
            "updated_at": _old_updated_at(60),
            "__repository": "repo1",
        }

        with patch.object(
            rest_client, "send_paginated_request", side_effect=_mock_paginated_for_pr_7
        ) as mock_request:
            enriched = await enrich_pull_requests_with_comments(
                rest_client,
                [pull_request],
                organization="test-org",
            )

        assert mock_request.call_count == 3
        assert "__comments" in enriched[0]
        assert len(enriched[0]["__comments"]) == 4

    async def test_attach_comments_fetches_when_updated_at_missing(
        self, rest_client: GithubRestClient
    ) -> None:
        pull_request = {"id": 700, "number": 7, "__repository": "repo1"}

        with patch.object(
            rest_client, "send_paginated_request", side_effect=_mock_paginated_for_pr_7
        ) as mock_request:
            enriched = await enrich_pull_requests_with_comments(
                rest_client,
                [pull_request],
                organization="test-org",
            )

        assert mock_request.call_count == 3
        assert "__comments" in enriched[0]
        assert len(enriched[0]["__comments"]) == 4

    async def test_attach_comments_fetches_only_selected_types(
        self, rest_client: GithubRestClient
    ) -> None:
        pull_request = {
            "id": 700,
            "number": 7,
            "__repository": "repo1",
        }

        with patch.object(
            rest_client, "send_paginated_request", side_effect=_mock_paginated_for_pr_7
        ) as mock_request:
            enriched = await attach_comments_to_pull_request(
                rest_client,
                pull_request,
                organization="test-org",
                comment_types=("comment",),
            )

        assert mock_request.call_count == 1
        assert [c["__commentType"] for c in enriched["__comments"]] == ["comment"]

    async def test_attach_comments_fetches_when_updated_at_unparseable(
        self, rest_client: GithubRestClient
    ) -> None:
        pull_request = {
            "id": 700,
            "number": 7,
            "updated_at": "not-a-date",
            "__repository": "repo1",
        }

        with patch.object(
            rest_client, "send_paginated_request", side_effect=_mock_paginated_for_pr_7
        ) as mock_request:
            enriched = await enrich_pull_requests_with_comments(
                rest_client,
                [pull_request],
                organization="test-org",
            )

        assert mock_request.call_count == 3
        assert "__comments" in enriched[0]
        assert len(enriched[0]["__comments"]) == 4


@pytest.mark.asyncio
async def test_enrich_pull_requests_with_comments_skips_dismissed_reviews(
    rest_client: GithubRestClient,
) -> None:
    dismissed = {
        **REVIEW,
        "id": 99,
        "state": "DISMISSED",
        "body": "No longer counts",
    }

    def mock_paginated(
        url: str, params: dict[str, Any] | None = None
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        if url.endswith("/pulls/7/reviews"):
            return _async_batches([dismissed, REVIEW])
        if url.endswith("/issues/7/comments"):
            return _async_batches([])
        if url.endswith("/pulls/7/comments"):
            return _async_batches([])
        raise AssertionError(url)

    pull_request = {"id": 700, "number": 7, "__repository": "repo1"}
    with patch.object(
        rest_client, "send_paginated_request", side_effect=mock_paginated
    ):
        enriched = await attach_comments_to_pull_request(
            rest_client, pull_request, organization="test-org"
        )

    assert [c["id"] for c in enriched["__comments"]] == [33]


def test_graphql_comment_mapping_skips_dismissed_reviews() -> None:
    comments = pull_request_comments_from_graphql_node(
        {
            "reviews": {
                "nodes": [
                    {
                        "databaseId": 99,
                        "body": "dismissed",
                        "submittedAt": "2026-10-01T00:00:00Z",
                        "url": "https://example/review/99",
                        "state": "DISMISSED",
                        "author": {"login": "reviewer"},
                    },
                    {
                        "databaseId": 33,
                        "body": "ok",
                        "submittedAt": "2026-10-01T02:00:00Z",
                        "url": "https://example/review/33",
                        "state": "APPROVED",
                        "author": {"login": "reviewer"},
                    },
                ]
            }
        },
        repo_name="repo1",
        pr_number=7,
        comment_types=frozenset({"review-summary"}),
        max_per_kind=50,
    )
    assert [item["id"] for item in comments] == [33]


def test_normalize_pull_request_comment_keeps_raw_review_fields() -> None:
    normalized = _normalize_pull_request_comment(
        REVIEW,
        repo_name="repo1",
        pull_request_number=7,
        comment_type="review-summary",
    )
    assert normalized["__commentId"] == "repo1/7/review-summary/33"
    assert normalized["__commentType"] == "review-summary"
    assert normalized["submitted_at"] == "2026-10-01T02:00:00Z"
    assert "created_at" not in normalized
    assert "updated_at" not in normalized
    assert normalized["html_url"].endswith("#pullrequestreview-33")
    assert normalized["user"]["login"] == "reviewer"
    assert "__createdAt" not in normalized
    assert "__updatedAt" not in normalized
    assert "__url" not in normalized
    assert "__body" not in normalized
    assert "__author" not in normalized
