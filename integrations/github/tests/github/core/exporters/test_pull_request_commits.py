from typing import Any, AsyncGenerator
from unittest.mock import patch

import pytest

from github.clients.http.rest_client import GithubRestClient
from github.core.exporters.pull_request_exporter.utils import (
    attach_comments_if_requested,
    attach_commits_if_requested,
)


def _async_batches(
    *batches: list[dict[str, Any]],
) -> AsyncGenerator[list[dict[str, Any]], None]:
    async def generator() -> AsyncGenerator[list[dict[str, Any]], None]:
        for batch in batches:
            yield batch

    return generator()


FIRST_COMMIT = {
    "sha": "aaa",
    "commit": {
        "author": {
            "name": "Cursor Agent",
            "email": "cursoragent@cursor.com",
            "date": "2026-11-01T00:00:00Z",
        },
        "message": "Add feature\n\nCo-authored-by: Dev <dev@example.com>",
    },
    "author": {"login": "cursoragent", "type": "User"},
    "parents": [{"sha": "000"}],
}
MERGE_COMMIT = {
    "sha": "bbb",
    "commit": {
        "author": {
            "name": "Dev",
            "email": "dev@example.com",
            "date": "2026-11-02T00:00:00Z",
        },
        "message": "Merge branch 'main'",
    },
    "author": {"login": "dev", "type": "User"},
    "parents": [{"sha": "aaa"}, {"sha": "ccc"}],
}

PULL_REQUEST = {"id": 700, "number": 7, "__repository": "repo1"}


def _mock_commits_for_pr_7(
    url: str, params: dict[str, Any] | None = None
) -> AsyncGenerator[list[dict[str, Any]], None]:
    if url.endswith("/repos/test-org/repo1/pulls/7/commits"):
        return _async_batches([FIRST_COMMIT], [MERGE_COMMIT])
    raise AssertionError(url)


@pytest.mark.asyncio
class TestAttachPullRequestCommits:
    async def test_attaches_raw_commits_across_pages_in_order(
        self, rest_client: GithubRestClient
    ) -> None:
        with patch.object(
            rest_client, "send_paginated_request", side_effect=_mock_commits_for_pr_7
        ) as mock_request:
            enriched = await attach_commits_if_requested(
                rest_client,
                [PULL_REQUEST],
                organization="test-org",
                include_commits=True,
            )

        mock_request.assert_called_once_with(
            f"{rest_client.base_url}/repos/test-org/repo1/pulls/7/commits"
        )
        assert enriched[0]["__commits"] == [FIRST_COMMIT, MERGE_COMMIT]
        assert enriched[0]["id"] == 700
        assert "__commits" not in PULL_REQUEST

    async def test_sets_empty_list_when_pull_request_has_no_commits(
        self, rest_client: GithubRestClient
    ) -> None:
        with patch.object(
            rest_client,
            "send_paginated_request",
            side_effect=lambda *_args, **_kwargs: _async_batches([]),
        ):
            enriched = await attach_commits_if_requested(
                rest_client,
                [PULL_REQUEST],
                organization="test-org",
                include_commits=True,
            )

        assert enriched[0]["__commits"] == []

    async def test_does_nothing_when_not_requested(
        self, rest_client: GithubRestClient
    ) -> None:
        with patch.object(rest_client, "send_paginated_request") as mock_request:
            enriched = await attach_commits_if_requested(
                rest_client,
                [PULL_REQUEST],
                organization="test-org",
                include_commits=False,
            )

        mock_request.assert_not_called()
        assert enriched == [PULL_REQUEST]

    async def test_skips_without_rest_client(self) -> None:
        enriched = await attach_commits_if_requested(
            None,
            [PULL_REQUEST],
            organization="test-org",
            include_commits=True,
        )

        assert enriched == [PULL_REQUEST]

    async def test_skips_pull_request_missing_repository(
        self, rest_client: GithubRestClient
    ) -> None:
        pull_request = {"id": 700, "number": 7}
        with patch.object(rest_client, "send_paginated_request") as mock_request:
            enriched = await attach_commits_if_requested(
                rest_client,
                [pull_request],
                organization="test-org",
                include_commits=True,
            )

        mock_request.assert_not_called()
        assert enriched == [pull_request]

    async def test_keeps_comments_attached_before_commits(
        self, rest_client: GithubRestClient
    ) -> None:
        def mock_paginated(
            url: str, params: dict[str, Any] | None = None
        ) -> AsyncGenerator[list[dict[str, Any]], None]:
            if url.endswith("/pulls/7/commits"):
                return _async_batches([FIRST_COMMIT])
            if url.endswith("/issues/7/comments"):
                return _async_batches([{"id": 11, "body": "hi"}])
            return _async_batches([])

        with patch.object(
            rest_client, "send_paginated_request", side_effect=mock_paginated
        ):
            with_comments = await attach_comments_if_requested(
                rest_client,
                [PULL_REQUEST],
                organization="test-org",
                include_comments=True,
            )
            enriched = await attach_commits_if_requested(
                rest_client,
                with_comments,
                organization="test-org",
                include_commits=True,
            )

        assert enriched[0]["__commits"] == [FIRST_COMMIT]
        assert [c["__commentId"] for c in enriched[0]["__comments"]] == [
            "repo1/7/comment/11"
        ]
