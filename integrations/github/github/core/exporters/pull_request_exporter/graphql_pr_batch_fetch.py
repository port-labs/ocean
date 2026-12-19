"""Fetch GitHub GraphQL data for a batch of pull request numbers."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

import httpx
from loguru import logger

from github.clients.http.graphql_client import GithubGraphQLClient
from github.helpers.exceptions import (
    GraphQLClientError,
    GraphQLForbiddenFieldError,
    GraphQLErrorGroup,
    RateLimitException,
)

T = TypeVar("T")

GRAPHQL_PR_BATCH_FETCH_ERRORS = (
    GraphQLErrorGroup,
    GraphQLForbiddenFieldError,
    GraphQLClientError,
    RateLimitException,
    httpx.HTTPError,
)


def is_graphql_query_too_heavy(error: Exception) -> bool:
    return isinstance(
        error, GraphQLErrorGroup
    ) or GithubGraphQLClient.is_query_too_expensive(error)


async def fetch_graphql_pr_batch(
    pr_numbers: list[int],
    *,
    organization: str,
    repo_name: str,
    query_label: str,
    fetch: Callable[[list[int]], Awaitable[dict[int, T]]],
    on_failure: Callable[[list[int]], dict[int, T]],
) -> dict[int, T]:
    """Run ``fetch`` for a batch of PR numbers; retries with smaller batches on failure."""
    if not pr_numbers:
        return {}
    try:
        return await fetch(pr_numbers)
    except GRAPHQL_PR_BATCH_FETCH_ERRORS as error:
        if is_graphql_query_too_heavy(error) and len(pr_numbers) > 1:
            middle = len(pr_numbers) // 2
            logger.warning(
                f"[GraphQL] {query_label} query for {organization}/"
                f"{repo_name}#{pr_numbers} was too heavy; retrying as "
                f"{middle} and {len(pr_numbers) - middle} pull request(s)"
            )
            left, right = await asyncio.gather(
                fetch_graphql_pr_batch(
                    pr_numbers[:middle],
                    organization=organization,
                    repo_name=repo_name,
                    query_label=query_label,
                    fetch=fetch,
                    on_failure=on_failure,
                ),
                fetch_graphql_pr_batch(
                    pr_numbers[middle:],
                    organization=organization,
                    repo_name=repo_name,
                    query_label=query_label,
                    fetch=fetch,
                    on_failure=on_failure,
                ),
            )
            return {**left, **right}
        logger.warning(
            f"[GraphQL] Failed to fetch {query_label} for "
            f"{organization}/{repo_name}#{pr_numbers}",
            exc_info=True,
        )
        return on_failure(pr_numbers)
