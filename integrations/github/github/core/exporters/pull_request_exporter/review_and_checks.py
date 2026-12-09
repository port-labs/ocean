"""GraphQL field flattening for review_decision and checks_status on pull requests."""

from typing import Any

from github.clients.client_factory import create_github_client_for_org
from github.helpers.utils import GithubClientType


def flatten_graphql_review_and_checks(pr_node: dict[str, Any]) -> None:
    if "reviewDecision" in pr_node:
        decision = pr_node.get("reviewDecision")
        pr_node["review_decision"] = (
            str(decision).lower() if decision is not None else None
        )
    if "statusCheckRollup" in pr_node:
        rollup = pr_node.get("statusCheckRollup") or {}
        state = rollup.get("state") if isinstance(rollup, dict) else None
        pr_node["checks_status"] = str(state).lower() if state is not None else None


async def enrich_pull_requests_with_review_and_checks(
    pull_requests: list[dict[str, Any]],
    *,
    organization: str,
    repo_name: str,
    include_review_and_check_status: bool,
) -> list[dict[str, Any]]:
    if not include_review_and_check_status or not pull_requests:
        return pull_requests

    from github.core.exporters.pull_request_exporter.review_and_checks_enricher import (
        GraphQLReviewAndChecksEnricher,
    )

    graphql_client = await create_github_client_for_org(
        organization, GithubClientType.GRAPHQL
    )
    await GraphQLReviewAndChecksEnricher(
        graphql_client, organization, repo_name
    ).enrich(pull_requests)
    return pull_requests
