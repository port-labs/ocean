from typing import Any
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock

import pytest

from github.core.exporters.pull_request_exporter.review_and_checks import (
    derive_review_decision_from_reviews,
    enrich_pull_request_review_and_checks,
    enrich_pull_requests_with_review_and_checks,
    flatten_graphql_review_and_checks,
    merge_checks_status_states,
    rollup_checks_status_from_check_runs,
)


@pytest.mark.parametrize(
    ("reviews", "expected"),
    [
        ([], None),
        (
            [
                {
                    "user": {"login": "alice"},
                    "state": "APPROVED",
                    "submitted_at": "2024-01-01T00:00:00Z",
                }
            ],
            "approved",
        ),
        (
            [
                {
                    "user": {"login": "alice"},
                    "state": "APPROVED",
                    "submitted_at": "2024-01-01T00:00:00Z",
                },
                {
                    "user": {"login": "bob"},
                    "state": "CHANGES_REQUESTED",
                    "submitted_at": "2024-01-02T00:00:00Z",
                },
            ],
            "changes_requested",
        ),
        (
            [
                {
                    "user": {"login": "alice"},
                    "state": "CHANGES_REQUESTED",
                    "submitted_at": "2024-01-01T00:00:00Z",
                },
                {
                    "user": {"login": "alice"},
                    "state": "APPROVED",
                    "submitted_at": "2024-01-02T00:00:00Z",
                },
            ],
            "approved",
        ),
        (
            [
                {
                    "user": {"login": "alice"},
                    "state": "CHANGES_REQUESTED",
                    "submitted_at": "2024-01-01T00:00:00Z",
                },
                {
                    "user": {"login": "alice"},
                    "state": "DISMISSED",
                    "submitted_at": "2024-01-02T00:00:00Z",
                },
            ],
            None,
        ),
        (
            [
                {
                    "user": {"login": "alice"},
                    "state": "COMMENTED",
                    "submitted_at": "2024-01-01T00:00:00Z",
                }
            ],
            None,
        ),
    ],
)
def test_derive_review_decision_from_reviews(
    reviews: list[dict[str, Any]], expected: str | None
) -> None:
    assert derive_review_decision_from_reviews(reviews) == expected


def test_flatten_graphql_review_and_checks() -> None:
    pr_node: dict[str, Any] = {
        "reviewDecision": "CHANGES_REQUESTED",
        "statusCheckRollup": {"state": "FAILURE"},
    }
    flatten_graphql_review_and_checks(pr_node)
    assert pr_node["review_decision"] == "changes_requested"
    assert pr_node["checks_status"] == "failure"


def test_flatten_graphql_review_and_checks_handles_nulls() -> None:
    pr_node: dict[str, Any] = {
        "reviewDecision": None,
        "statusCheckRollup": None,
    }
    flatten_graphql_review_and_checks(pr_node)
    assert pr_node["review_decision"] is None
    assert pr_node["checks_status"] is None


@pytest.mark.asyncio
async def test_enrich_pull_request_review_and_checks() -> None:
    async def reviews_pages(
        *_args: Any, **_kwargs: Any
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        yield [
            {
                "user": {"login": "alice"},
                "state": "CHANGES_REQUESTED",
                "submitted_at": "2024-01-01T00:00:00Z",
            }
        ]

    client = MagicMock()
    client.base_url = "https://api.github.com"

    async def api_request(
        endpoint: str, *args: Any, **kwargs: Any
    ) -> dict[str, Any] | None:
        if endpoint.endswith("/status"):
            return {"state": "success"}
        if endpoint.endswith("/check-runs"):
            return {
                "check_runs": [
                    {
                        "status": "COMPLETED",
                        "conclusion": "FAILURE",
                    }
                ]
            }
        return None

    client.send_api_request = AsyncMock(side_effect=api_request)
    client.send_paginated_request = MagicMock(side_effect=reviews_pages)

    pr = {
        "number": 12,
        "head": {"sha": "abc123"},
    }
    enriched = await enrich_pull_request_review_and_checks(client, "org", "repo", pr)

    assert enriched["checks_status"] == "failure"
    assert enriched["review_decision"] == "changes_requested"


def test_rollup_checks_status_from_check_runs() -> None:
    assert (
        rollup_checks_status_from_check_runs(
            [{"status": "COMPLETED", "conclusion": "FAILURE"}]
        )
        == "failure"
    )
    assert merge_checks_status_states("success", "failure") == "failure"


@pytest.mark.asyncio
async def test_enrich_pull_requests_with_review_and_checks_noop_when_disabled() -> None:
    client = MagicMock()
    prs = [{"number": 1}]
    result = await enrich_pull_requests_with_review_and_checks(
        client,
        prs,
        organization="org",
        repo_name="repo",
        include_review_and_check_status=False,
    )
    assert result == prs
    client.send_api_request.assert_not_called()
