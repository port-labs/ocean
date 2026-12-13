"""Attach ``__commits`` on GraphQL pull requests via separate commit queries."""

import asyncio
from itertools import batched
from typing import Any
from collections.abc import Mapping

import httpx
from loguru import logger

from github.clients.http.graphql_client import GithubGraphQLClient
from github.helpers.exceptions import (
    GraphQLClientError,
    GraphQLErrorGroup,
    RateLimitException,
)
from github.helpers.gql_queries import (
    PULL_REQUEST_COMMITS_PAGE_SIZE,
    generate_pull_requests_commits_gql,
    required_checks_alias,
)

GRAPHQL_PRS_PER_COMMITS_QUERY = 5
# GitHub lists at most 250 commits per pull request.
MAX_COMMIT_PAGES_PER_PR = 3

_FETCH_ERRORS = (
    GraphQLErrorGroup,
    GraphQLClientError,
    RateLimitException,
    httpx.HTTPError,
)


def _is_too_heavy(error: Exception) -> bool:
    return isinstance(
        error, GraphQLErrorGroup
    ) or GithubGraphQLClient.is_query_too_expensive(error)


def _git_actor(actor: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(actor, dict):
        return None
    return {
        "name": actor.get("name"),
        "email": actor.get("email"),
        "date": actor.get("date"),
    }


def map_graphql_commit(commit: dict[str, Any]) -> dict[str, Any]:
    """Map a GraphQL ``Commit`` into the REST list pull request commits item shape.

    GraphQL only links commit authors to ``User`` accounts, so authors that are bots
    or not linked to any GitHub user get ``author: null``.
    """
    author = commit.get("author") or {}
    user = author.get("user")
    return {
        "sha": commit.get("oid"),
        "html_url": commit.get("url"),
        "commit": {
            "author": _git_actor(author),
            "committer": _git_actor(commit.get("committer")),
            "message": commit.get("message"),
        },
        "author": {"login": user.get("login")} if isinstance(user, dict) else None,
        "parents": [
            {"sha": parent.get("oid")}
            for parent in (commit.get("parents") or {}).get("nodes") or []
        ],
    }


class GraphQLPullRequestCommitsEnricher:
    """Fetch PR commits with GraphQL (not embedded in the list PR query).

    Pull requests are read in small aliased batches, following the commits cursor of
    any pull request with more commits than a page. A pull request whose commits
    could not be read is left without ``__commits``.
    """

    def __init__(
        self,
        client: GithubGraphQLClient,
        organization: str,
        repo_name: str,
    ) -> None:
        self._client = client
        self._organization = organization
        self._repo_name = repo_name

    async def enrich(self, pull_requests: list[dict[str, Any]]) -> None:
        """Set ``__commits`` (oldest first) on each pull request, in place."""
        numbers = [pr["number"] for pr in pull_requests if pr.get("number") is not None]
        if not numbers:
            return

        chunks = [
            list(chunk) for chunk in batched(numbers, GRAPHQL_PRS_PER_COMMITS_QUERY)
        ]
        commits_by_number: dict[int, list[dict[str, Any]]] = {}
        for chunk_commits in await asyncio.gather(
            *(self._fetch_chunk(chunk) for chunk in chunks)
        ):
            commits_by_number.update(chunk_commits)

        for pull_request in pull_requests:
            number = pull_request.get("number")
            if number in commits_by_number:
                pull_request["__commits"] = commits_by_number[number]

    async def _fetch_chunk(self, numbers: list[int]) -> dict[int, list[dict[str, Any]]]:
        try:
            return await self._read_chunk(numbers)
        except _FETCH_ERRORS as error:
            if _is_too_heavy(error) and len(numbers) > 1:
                middle = len(numbers) // 2
                logger.warning(
                    f"[GraphQL] Pull request commits query for {self._organization}/"
                    f"{self._repo_name}#{numbers} was too heavy; retrying as "
                    f"{middle} and {len(numbers) - middle} pull request(s)"
                )
                left, right = await asyncio.gather(
                    self._fetch_chunk(numbers[:middle]),
                    self._fetch_chunk(numbers[middle:]),
                )
                return {**left, **right}
            logger.warning(
                f"[GraphQL] Failed to fetch pull request commits for "
                f"{self._organization}/{self._repo_name}#{numbers}",
                exc_info=True,
            )
            return {}

    async def _read_chunk(self, numbers: list[int]) -> dict[int, list[dict[str, Any]]]:
        commits: dict[int, list[dict[str, Any]]] = {number: [] for number in numbers}
        cursors: dict[int, str | None] = {number: None for number in numbers}
        pages_read = {number: 0 for number in numbers}

        while cursors:
            repository = await self._query(cursors)
            next_cursors: dict[int, str | None] = {}
            for number, cursor in cursors.items():
                pr_node = repository.get(required_checks_alias(number))
                if not isinstance(pr_node, dict):
                    commits.pop(number, None)
                    continue

                connection = pr_node.get("commits") or {}
                commits[number].extend(
                    map_graphql_commit(node["commit"])
                    for node in connection.get("nodes") or []
                    if isinstance(node, dict) and isinstance(node.get("commit"), dict)
                )
                pages_read[number] += 1

                page_info = connection.get("pageInfo") or {}
                end_cursor = page_info.get("endCursor")
                if not page_info.get("hasNextPage") or not end_cursor:
                    continue
                if (
                    pages_read[number] >= MAX_COMMIT_PAGES_PER_PR
                    or end_cursor == cursor
                ):
                    logger.warning(
                        f"[GraphQL] Stopped reading the commits of {self._organization}/"
                        f"{self._repo_name}#{number} after {pages_read[number]} page(s)"
                    )
                    continue
                next_cursors[number] = end_cursor
            cursors = next_cursors

        for number, pr_commits in commits.items():
            logger.info(
                f"[GraphQL] Fetched {len(pr_commits)} pull request commits for "
                f"{self._organization}/{self._repo_name}#{number}"
            )
        return commits

    async def _query(self, cursors: Mapping[int, str | None]) -> dict[str, Any]:
        variables = {"organization": self._organization, "repo": self._repo_name}
        payload = self._client.build_graphql_payload(
            generate_pull_requests_commits_gql(cursors),
            variables,
            page_size=PULL_REQUEST_COMMITS_PAGE_SIZE,
        )
        response = await self._client.send_api_request(
            self._client.base_url,
            method="POST",
            json_data=payload,
            query_path="repository.pullRequest.commits",
            query_params={**variables, "pullRequests": list(cursors)},
        )
        if not response:
            return {}
        return ((response.get("data") or {}).get("repository")) or {}
