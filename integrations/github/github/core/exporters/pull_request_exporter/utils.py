import asyncio
from datetime import UTC, datetime
from typing import Any, cast
from collections.abc import AsyncIterator, Callable, Iterable

import httpx
from loguru import logger

from github.clients.http.rest_client import GithubRestClient
from github.helpers.pull_request_comments import (
    ALL_PULL_REQUEST_COMMENT_TYPES,
    CommentType,
    is_dismissed_review_summary,
)

DEFAULT_PR_COMMENT_ENRICH_CONCURRENCY = 8
DEFAULT_PR_COMMIT_ENRICH_CONCURRENCY = 8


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


async def attach_commits_to_pull_request(
    client: GithubRestClient,
    pull_request: dict[str, Any],
    *,
    organization: str,
) -> dict[str, Any]:
    """Attach ``__commits`` (oldest first) on one pull request via the REST list commits API."""
    repo_name = cast(str, pull_request.get("__repository") or "")
    if not repo_name:
        logger.warning("Skipping commits fetch: pull request is missing __repository")
        return pull_request

    pr_number = pull_request["number"]
    endpoint = f"{_repo_url(client, organization, repo_name)}/pulls/{pr_number}/commits"
    commits: list[dict[str, Any]] = []
    try:
        # A default-ignored 403/404 would end the pagination as if there were no
        # more commits, attaching an empty or truncated list: raise it instead.
        async for batch in client.send_paginated_request(
            endpoint, ignore_default_errors=False
        ):
            if batch:
                logger.info(
                    f"Fetched {len(batch)} pull request commits for "
                    f"{organization}/{repo_name}#{pr_number}"
                )
                commits.extend(batch)
    except httpx.HTTPError:
        # One pull request's commits must not fail the whole batch: leave it
        # without ``__commits``, as the GraphQL enricher does.
        logger.warning(
            f"Failed to fetch pull request commits for "
            f"{organization}/{repo_name}#{pr_number}",
            exc_info=True,
        )
        return pull_request
    return {**pull_request, "__commits": commits}


async def enrich_pull_requests_with_commits(
    client: GithubRestClient,
    pull_requests: list[dict[str, Any]],
    *,
    organization: str,
    max_concurrency: int = DEFAULT_PR_COMMIT_ENRICH_CONCURRENCY,
) -> list[dict[str, Any]]:
    """Fetch commits for each pull request and set ``__commits`` (bounded parallelism)."""
    if not pull_requests:
        return []

    semaphore = asyncio.Semaphore(max(1, max_concurrency))

    async def enrich_one(pull_request: dict[str, Any]) -> dict[str, Any]:
        async with semaphore:
            return await attach_commits_to_pull_request(
                client, pull_request, organization=organization
            )

    return list(await asyncio.gather(*(enrich_one(pr) for pr in pull_requests)))
