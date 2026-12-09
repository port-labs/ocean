from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from github.core.exporters.pull_request_exporter.review_and_checks import (
    enrich_pull_requests_with_review_and_checks,
    flatten_graphql_review_and_checks,
)
from github.core.exporters.pull_request_exporter.review_and_checks_enricher import (
    GraphQLReviewAndChecksEnricher,
)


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
async def test_graphql_review_and_checks_enricher() -> None:
    client = MagicMock()
    client.base_url = "https://api.github.com"
    client.build_graphql_payload = MagicMock(return_value={"query": "q"})
    client.send_api_request = AsyncMock(
        return_value={
            "data": {
                "repository": {
                    "pr_12": {
                        "reviewDecision": "CHANGES_REQUESTED",
                        "statusCheckRollup": {"state": "FAILURE"},
                    }
                }
            }
        }
    )

    pull_requests = [{"number": 12}]
    await GraphQLReviewAndChecksEnricher(client, "org", "repo").enrich(pull_requests)

    assert pull_requests[0]["review_decision"] == "changes_requested"
    assert pull_requests[0]["checks_status"] == "failure"


