"""REST/GraphQL helpers for review_decision and checks_status on pull requests."""

import asyncio
from typing import Any

from github.clients.http.rest_client import GithubRestClient

_REVIEW_DECISION_STATES = frozenset({"APPROVED", "CHANGES_REQUESTED", "DISMISSED"})
_ENRICH_CONCURRENCY = 10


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


def derive_review_decision_from_reviews(reviews: list[dict[str, Any]]) -> str | None:
    latest_by_user: dict[str, str] = {}
    for review in sorted(reviews, key=lambda item: item.get("submitted_at") or ""):
        user = (review.get("user") or {}).get("login")
        state = review.get("state")
        if not user or state not in _REVIEW_DECISION_STATES:
            continue
        if state == "DISMISSED":
            latest_by_user.pop(user, None)
        else:
            latest_by_user[user] = state
    if not latest_by_user:
        return None
    if any(state == "CHANGES_REQUESTED" for state in latest_by_user.values()):
        return "changes_requested"
    if all(state == "APPROVED" for state in latest_by_user.values()):
        return "approved"
    return "review_required"


def checks_status_from_check_runs(check_runs: list[dict[str, Any]]) -> str | None:
    if not check_runs:
        return None
    pending = False
    for run in check_runs:
        status = str(run.get("status") or "").upper()
        if status in {"QUEUED", "IN_PROGRESS", "PENDING", "WAITING"}:
            pending = True
            continue
        if status == "COMPLETED" and str(run.get("conclusion") or "").upper() in {
            "FAILURE",
            "CANCELLED",
            "TIMED_OUT",
            "ACTION_REQUIRED",
        }:
            return "failure"
    return "pending" if pending else "success"


async def _fetch_checks_status(
    client: GithubRestClient,
    organization: str,
    repo_name: str,
    head_sha: str | None,
) -> str | None:
    if not head_sha:
        return None
    endpoint = f"{client.base_url}/repos/{organization}/{repo_name}/commits/{head_sha}/check-runs"
    response = await client.send_api_request(endpoint, params={"per_page": 100})
    if not response:
        return None
    return checks_status_from_check_runs(response.get("check_runs") or [])


async def _fetch_review_decision(
    client: GithubRestClient,
    organization: str,
    repo_name: str,
    pr_number: int | None,
) -> str | None:
    if not pr_number:
        return None
    endpoint = (
        f"{client.base_url}/repos/{organization}/{repo_name}/pulls/{pr_number}/reviews"
    )
    reviews: list[dict[str, Any]] = []
    async for page in client.send_paginated_request(endpoint):
        reviews.extend(page)
    return derive_review_decision_from_reviews(reviews)


async def enrich_pull_requests_with_review_and_checks(
    client: GithubRestClient,
    pull_requests: list[dict[str, Any]],
    *,
    organization: str,
    repo_name: str,
    include_review_and_check_status: bool,
    max_concurrency: int = _ENRICH_CONCURRENCY,
) -> list[dict[str, Any]]:
    if not include_review_and_check_status or not pull_requests:
        return pull_requests

    semaphore = asyncio.Semaphore(max(1, max_concurrency))

    async def enrich_one(pull_request: dict[str, Any]) -> dict[str, Any]:
        async with semaphore:
            head_sha = (pull_request.get("head") or {}).get("sha")
            checks_status, review_decision = await asyncio.gather(
                _fetch_checks_status(client, organization, repo_name, head_sha),
                _fetch_review_decision(
                    client, organization, repo_name, pull_request.get("number")
                ),
            )
            pull_request["checks_status"] = checks_status
            pull_request["review_decision"] = review_decision
            return pull_request

    return list(await asyncio.gather(*(enrich_one(pr) for pr in pull_requests)))
