"""Attach review decision and CI checks status onto pull request payloads.

GraphQL already returns ``reviewDecision`` and ``statusCheckRollup.state``; those
are flattened to snake_case. REST needs extra calls (check runs + reviews, and
legacy commit status) because neither field exists on the pull request resource.
"""

from __future__ import annotations

import asyncio
from typing import Any

from loguru import logger

from github.clients.http.rest_client import GithubRestClient

_REVIEW_DECISION_STATES = frozenset({"APPROVED", "CHANGES_REQUESTED", "DISMISSED"})
_DEFAULT_CONCURRENCY = 10
_CHECK_RUNS_PAGE_SIZE = 100
_CHECK_RUN_FAILURE_CONCLUSIONS = frozenset(
    {"FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"}
)
_CHECK_RUN_PENDING_STATUSES = frozenset(
    {"QUEUED", "IN_PROGRESS", "WAITING", "PENDING", "REQUESTED"}
)


def flatten_graphql_review_and_checks(pr_node: dict[str, Any]) -> None:
    """Copy GraphQL review/CI fields onto snake_case keys used by mappings."""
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
    """Approximate GitHub's reviewDecision from REST review payloads.

    Uses each reviewer's latest decisive review (APPROVED / CHANGES_REQUESTED).
    DISMISSED clears that reviewer's decision. This mirrors common cases of
    GraphQL ``reviewDecision`` but does not account for branch protection /
    CODEOWNERS required-reviewer rules.
    """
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


def rollup_checks_status_from_check_runs(
    check_runs: list[dict[str, Any]],
) -> str | None:
    """Roll up Check Run payloads to a single status aligned with GraphQL rollup."""
    if not check_runs:
        return None

    has_pending = False
    for run in check_runs:
        status = str(run.get("status") or "").upper()
        if status in _CHECK_RUN_PENDING_STATUSES:
            has_pending = True
            continue
        if status != "COMPLETED":
            continue
        conclusion = str(run.get("conclusion") or "").upper()
        if conclusion in _CHECK_RUN_FAILURE_CONCLUSIONS:
            return "failure"

    if has_pending:
        return "pending"
    return "success"


def merge_checks_status_states(*states: str | None) -> str | None:
    """Pick the worst status among legacy commit status and check-run rollup."""
    normalized = [str(state).lower() for state in states if state]
    if not normalized:
        return None
    if any(state in {"failure", "error"} for state in normalized):
        return "failure"
    if any(state == "pending" for state in normalized):
        return "pending"
    return "success"


async def _fetch_legacy_commit_status(
    client: GithubRestClient,
    organization: str,
    repo_name: str,
    head_sha: str | None,
) -> str | None:
    if not head_sha:
        return None
    endpoint = (
        f"{client.base_url}/repos/{organization}/{repo_name}/commits/{head_sha}/status"
    )
    response = await client.send_api_request(endpoint)
    if not response:
        return None
    state = response.get("state")
    return str(state).lower() if state else None


async def _fetch_all_check_runs(
    client: GithubRestClient,
    organization: str,
    repo_name: str,
    head_sha: str,
) -> list[dict[str, Any]]:
    endpoint = f"{client.base_url}/repos/{organization}/{repo_name}/commits/{head_sha}/check-runs"
    all_runs: list[dict[str, Any]] = []
    page = 1
    while True:
        response = await client.send_api_request(
            endpoint,
            params={"per_page": _CHECK_RUNS_PAGE_SIZE, "page": page},
        )
        if not response:
            break
        batch = response.get("check_runs") or []
        if not isinstance(batch, list) or not batch:
            break
        all_runs.extend(batch)
        if len(batch) < _CHECK_RUNS_PAGE_SIZE:
            break
        page += 1
    return all_runs


async def _fetch_checks_status(
    client: GithubRestClient,
    organization: str,
    repo_name: str,
    head_sha: str | None,
) -> str | None:
    if not head_sha:
        return None
    legacy_status, check_runs = await asyncio.gather(
        _fetch_legacy_commit_status(client, organization, repo_name, head_sha),
        _fetch_all_check_runs(client, organization, repo_name, head_sha),
    )
    check_run_status = rollup_checks_status_from_check_runs(check_runs)
    return merge_checks_status_states(legacy_status, check_run_status)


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


async def enrich_pull_request_review_and_checks(
    client: GithubRestClient,
    organization: str,
    repo_name: str,
    pull_request: dict[str, Any],
) -> dict[str, Any]:
    """Attach ``review_decision`` and ``checks_status`` onto one REST PR in-place."""
    pr_number = pull_request.get("number")
    head_sha = (pull_request.get("head") or {}).get("sha")

    checks_status, review_decision = await asyncio.gather(
        _fetch_checks_status(client, organization, repo_name, head_sha),
        _fetch_review_decision(client, organization, repo_name, pr_number),
    )
    pull_request["checks_status"] = checks_status
    pull_request["review_decision"] = review_decision
    return pull_request


async def enrich_pull_requests_with_review_and_checks(
    client: GithubRestClient,
    pull_requests: list[dict[str, Any]],
    *,
    organization: str,
    repo_name: str,
    include_review_and_check_status: bool,
    max_concurrency: int = _DEFAULT_CONCURRENCY,
) -> list[dict[str, Any]]:
    """Fetch review/checks fields for each PR (bounded parallelism)."""
    if not include_review_and_check_status or not pull_requests:
        return pull_requests

    semaphore = asyncio.Semaphore(max(1, max_concurrency))

    async def enrich_one(pr: dict[str, Any]) -> dict[str, Any]:
        async with semaphore:
            try:
                return await enrich_pull_request_review_and_checks(
                    client, organization, repo_name, pr
                )
            except Exception:
                logger.warning(
                    "Failed to enrich review/checks status for "
                    f"{organization}/{repo_name}#{pr.get('number')}",
                    exc_info=True,
                )
                pr.setdefault("review_decision", None)
                pr.setdefault("checks_status", None)
                return pr

    return list(await asyncio.gather(*(enrich_one(pr) for pr in pull_requests)))
