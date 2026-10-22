import asyncio
from datetime import UTC, datetime
from typing import Any, Optional, cast
from collections.abc import AsyncIterator, Callable, Iterable

from loguru import logger

from github.clients.http.rest_client import GithubRestClient
from github.helpers.pull_request_comments import (
    ALL_PULL_REQUEST_COMMENT_TYPES,
    CommentType,
    is_dismissed_review_summary,
)

DEFAULT_PR_COMMENT_ENRICH_CONCURRENCY = 8


def matches_pull_request_selector_states(
    state: str | None, selector_states: Iterable[str]
) -> bool:
    """Whether a fetched PR belongs in the mapping. GraphQL ``merged`` counts as ``closed``."""
    if not state:
        return True
    normalized = "closed" if state.lower() == "merged" else state.lower()
    return normalized in {item.lower() for item in selector_states}


def filter_prs_by_date(
    prs: list[dict[str, Any]], date_field: str, cutoff: datetime
) -> list[dict[str, Any]]:

    return [
        pr
        for pr in prs
        if (
            (value := pr.get(date_field))
            and datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
            >= cutoff
        )
    ]


async def paginate_closed_pull_requests(
    pages: AsyncIterator[list[dict[str, Any]]],
    *,
    enrich: Callable[[dict[str, Any]], dict[str, Any]],
    max_results: int | None,
    cutoff: datetime | None,
    include_field: str,
    stop_field: str,
    log_prefix: str,
    repo_name: str,
    organization: str,
) -> AsyncIterator[list[dict[str, Any]]]:
    """Paginate closed pull requests for both the REST and GraphQL exporters.

    Each page is filtered by ``include_field`` against ``cutoff`` and capped to
    ``max_results`` (counting in-window PRs); pagination stops at the cutoff via
    ``stop_field``.
    """
    if cutoff is None:
        raise ValueError("paginate_closed_pull_requests requires a cutoff")

    total_count = 0
    async for page in pages:
        if not page:
            logger.info(
                f"{log_prefix} No more closed pull requests returned for repository "
                f"{repo_name} from {organization}; stopping."
            )
            break

        in_window = filter_prs_by_date(page, include_field, cutoff)
        if max_results is not None:
            remaining = max_results - total_count
            if remaining <= 0:
                break
            in_window = in_window[:remaining]

        batch = [enrich(pr) for pr in in_window]
        if batch:
            logger.info(
                f"{log_prefix} Fetched closed pull requests batch of {len(batch)} "
                f"from {repo_name} from {organization} "
                f"(total so far: {total_count + len(in_window)})"
            )
            yield batch
        total_count += len(in_window)

        # pages are sorted by stop_field desc and closed_at <= updated_at, so once the
        # last item predates the cutoff no later page can hold an in-window PR.
        if not filter_prs_by_date(page[-1:], stop_field, cutoff):
            logger.info(
                f"{log_prefix} Reached cutoff for closed pull requests of "
                f"{repo_name} from {organization}; stopping."
            )
            break

    logger.info(
        f"{log_prefix} Fetched total of {total_count} closed pull requests "
        f"from {organization}/{repo_name}"
    )


def _normalize_pull_request_comment(
    raw: dict[str, Any],
    *,
    repo_name: str,
    pull_request_number: int,
    comment_type: CommentType,
) -> dict[str, Any]:
    """Keep raw GitHub comment fields and attach only derived identifiers.

    Conversation comments, inline review comments, and review bodies come from
    different GitHub APIs. Map from the raw fields (``body``, ``user.login``,
    ``created_at`` / ``submitted_at``, ``html_url``). ``__commentId`` includes
    the PR number and comment type because GitHub comment id spaces collide.
    """
    return {
        **raw,
        "__commentId": f"{repo_name}/{pull_request_number}/{comment_type}/{raw['id']}",
        "__commentType": comment_type,
    }


def _repo_url(client: GithubRestClient, organization: str, repo_name: str) -> str:
    return f"{client.base_url}/repos/{organization}/{repo_name}"


def _should_include_raw_comment(raw: dict[str, Any], comment_type: CommentType) -> bool:
    return not (comment_type == "review-summary" and is_dismissed_review_summary(raw))


async def _fetch_pull_request_comments(
    client: GithubRestClient,
    *,
    organization: str,
    repo_name: str,
    pr_number: int,
    comment_types: tuple[CommentType, ...] | None = None,
) -> list[dict[str, Any]]:
    selected_types = set(comment_types or ALL_PULL_REQUEST_COMMENT_TYPES)
    repo_url = _repo_url(client, organization, repo_name)
    list_endpoints: tuple[tuple[str, CommentType], ...] = (
        (f"{repo_url}/issues/{pr_number}/comments", "comment"),
        (f"{repo_url}/pulls/{pr_number}/comments", "review"),
        (f"{repo_url}/pulls/{pr_number}/reviews", "review-summary"),
    )
    comments: list[dict[str, Any]] = []
    for endpoint, comment_type in list_endpoints:
        if comment_type not in selected_types:
            continue
        async for batch in client.send_paginated_request(endpoint):
            normalized = [
                _normalize_pull_request_comment(
                    item,
                    repo_name=repo_name,
                    pull_request_number=pr_number,
                    comment_type=comment_type,
                )
                for item in batch
                if _should_include_raw_comment(item, comment_type)
            ]
            if normalized:
                logger.info(
                    f"Fetched {len(normalized)} pull request {comment_type} "
                    f"items for {organization}/{repo_name}#{pr_number}"
                )
                comments.extend(normalized)
    return comments


async def attach_comments_to_pull_request(
    client: GithubRestClient,
    pull_request: dict[str, Any],
    *,
    organization: str,
    comment_types: tuple[CommentType, ...] | None = None,
) -> dict[str, Any]:
    """Attach ``__comments`` on one pull request via the REST list comment APIs."""
    repo_name = cast(str, pull_request.get("__repository") or "")
    if not repo_name:
        logger.warning("Skipping comments fetch: pull request is missing __repository")
        return pull_request

    comments = await _fetch_pull_request_comments(
        client,
        organization=organization,
        repo_name=repo_name,
        pr_number=pull_request["number"],
        comment_types=comment_types,
    )
    with_comments = dict(pull_request)
    with_comments["__comments"] = comments
    return with_comments


async def enrich_pull_requests_with_comments(
    client: GithubRestClient,
    pull_requests: list[dict[str, Any]],
    *,
    organization: str,
    comment_types: tuple[CommentType, ...] | None = None,
    max_concurrency: int = DEFAULT_PR_COMMENT_ENRICH_CONCURRENCY,
) -> list[dict[str, Any]]:
    """Fetch comments for each pull request and set ``__comments`` (bounded parallelism)."""
    if not pull_requests:
        return []

    semaphore = asyncio.Semaphore(max(1, max_concurrency))

    async def enrich_one(pull_request: dict[str, Any]) -> dict[str, Any]:
        async with semaphore:
            return await attach_comments_to_pull_request(
                client,
                pull_request,
                organization=organization,
                comment_types=comment_types,
            )

    return list(await asyncio.gather(*(enrich_one(pr) for pr in pull_requests)))


_REVIEW_DECISION_STATES = frozenset({"APPROVED", "CHANGES_REQUESTED", "DISMISSED"})
_DEFAULT_CONCURRENCY = 10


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


def derive_review_decision_from_reviews(reviews: list[dict[str, Any]]) -> Optional[str]:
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


async def _fetch_checks_status(
    client: GithubRestClient,
    organization: str,
    repo_name: str,
    head_sha: Optional[str],
) -> Optional[str]:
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


async def _fetch_review_decision(
    client: GithubRestClient,
    organization: str,
    repo_name: str,
    pr_number: Optional[int],
) -> Optional[str]:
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


async def attach_review_and_checks_if_requested(
    client: GithubRestClient,
    pull_requests: list[dict[str, Any]],
    *,
    organization: str,
    repo_name: str,
    include_review_and_check_status: bool,
    concurrency: int = _DEFAULT_CONCURRENCY,
) -> list[dict[str, Any]]:
    """Enrich REST PRs when the selector asks for review decision and checks status."""
    if not include_review_and_check_status or not pull_requests:
        return pull_requests

    semaphore = asyncio.Semaphore(concurrency)

    async def _enrich(pr: dict[str, Any]) -> dict[str, Any]:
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

    return list(await asyncio.gather(*[_enrich(pr) for pr in pull_requests]))
