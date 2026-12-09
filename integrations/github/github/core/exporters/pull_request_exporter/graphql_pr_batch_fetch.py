"""Bisect GitHub GraphQL aliased pull-request batch queries when they are too heavy."""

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


async def fetch_graphql_pr_batch_with_bisect(
    numbers: list[int],
    *,
    organization: str,
    repo_name: str,
    query_label: str,
    fetch: Callable[[list[int]], Awaitable[dict[int, T]]],
    on_failure: Callable[[list[int]], dict[int, T]],
) -> dict[int, T]:
    """Run ``fetch`` for a batch of PR numbers; split the batch when GitHub rejects size."""
    if not numbers:
        return {}
    try:
        return await fetch(numbers)
    except GRAPHQL_PR_BATCH_FETCH_ERRORS as error:
        if is_graphql_query_too_heavy(error) and len(numbers) > 1:
            middle = len(numbers) // 2
            logger.warning(
                f"[GraphQL] {query_label} query for {organization}/"
                f"{repo_name}#{numbers} was too heavy; retrying as "
                f"{middle} and {len(numbers) - middle} pull request(s)"
            )
            left, right = await asyncio.gather(
                fetch_graphql_pr_batch_with_bisect(
                    numbers[:middle],
                    organization=organization,
                    repo_name=repo_name,
                    query_label=query_label,
                    fetch=fetch,
                    on_failure=on_failure,
                ),
                fetch_graphql_pr_batch_with_bisect(
                    numbers[middle:],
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
            f"{organization}/{repo_name}#{numbers}",
            exc_info=True,
        )
        return on_failure(numbers)
