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
    GraphQLForbiddenFieldError,
    RateLimitException,
)
from github.helpers.gql_queries import (
    PULL_REQUEST_COMMITS_PAGE_SIZE,
    generate_pull_requests_commits_gql,
    required_checks_alias,
)

GRAPHQL_PRS_PER_COMMITS_QUERY = 5
# GitHub lists at most 250 commits per pull request. Reading stops at a commit count,
# not a page count: the transport shrinks ``first`` on gateway timeouts, so a page
# can hold fewer than PULL_REQUEST_COMMITS_PAGE_SIZE commits.
MAX_COMMITS_PER_PR = 250
# Page sizes of the commits to try when GitHub rejects a single pull request's query
# as too heavy, as in ``GraphQLRequiredChecksEnricher``. A query for several pull
# requests is split by the caller instead (see ``_query``).
_COMMITS_PAGE_SIZE_BACKOFF = (PULL_REQUEST_COMMITS_PAGE_SIZE, 50, 25, 10)

_FETCH_ERRORS = (
    GraphQLErrorGroup,
    GraphQLForbiddenFieldError,
    GraphQLClientError,
    RateLimitException,
    httpx.HTTPError,
)


def _should_split_chunk(error: Exception) -> bool:
    """Whether the error may come from the query's size, so a query for fewer pull
    requests may succeed.

    Either a ``GraphQLErrorGroup`` (errors in the response body, often timeouts or
    resource limits on big queries) or a 502/504/499 gateway timeout (the query ran
    past GitHub's execution limit, after the transport already shrank the page).
    """
    return isinstance(
        error, GraphQLErrorGroup
    ) or GithubGraphQLClient.is_query_too_expensive(error)


def _smaller_page_size(page_size: int) -> int | None:
    """The next page size down in ``_COMMITS_PAGE_SIZE_BACKOFF``, or None at the smallest."""
    smaller = [size for size in _COMMITS_PAGE_SIZE_BACKOFF if size < page_size]
    return smaller[0] if smaller else None


def _rest_user(actor: dict[str, Any] | None) -> dict[str, Any] | None:
    """Map a GitActor's linked ``User`` into the REST ``author``/``committer`` shape."""
    user = actor.get("user") if isinstance(actor, dict) else None
    if not isinstance(user, dict):
        return None
    return {
        "login": user.get("login"),
        "id": user.get("databaseId"),
        "node_id": user.get("id"),
        "avatar_url": user.get("avatarUrl"),
        "html_url": user.get("url"),
        "type": "User",
    }


# GraphQL ``GitSignatureState`` values whose lowercase differs from REST's
# ``verification.reason``; the others match once lowercased.
_REST_SIGNATURE_REASONS = {
    "MALFORMED_SIG": "malformed_signature",
    "UNKNOWN_SIG_TYPE": "unknown_signature_type",
}


def _verification(signature: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(signature, dict):
        return {"verified": False, "reason": "unsigned"}
    state = signature.get("state")
    # Lowercased to match REST's ``verification.reason`` (GraphQL is uppercase).
    reason = (
        _REST_SIGNATURE_REASONS.get(state, state.lower())
        if isinstance(state, str)
        else None
    )
    return {"verified": bool(signature.get("isValid")), "reason": reason}


def map_graphql_commit(commit: dict[str, Any]) -> dict[str, Any]:
    """Map a GraphQL ``Commit`` into the REST list pull request commits item shape.

    The result is close to the REST item: there is no API ``url``,
    ``commit.verification`` carries only ``verified`` and ``reason``, and
    ``commit.author``/``commit.committer`` keep GraphQL's extra ``user``. GraphQL only
    links commit authors and committers to ``User`` accounts, so ones that are bots
    or not linked to any GitHub user get ``null``.
    """
    author = commit.get("author")
    committer = commit.get("committer")
    tree = commit.get("tree")
    return {
        "sha": commit.get("oid"),
        "node_id": commit.get("id"),
        "html_url": commit.get("url"),
        "commit": {
            "author": author,
            "committer": committer,
            "message": commit.get("message"),
            "tree": {"sha": tree.get("oid")} if isinstance(tree, dict) else None,
            "verification": _verification(commit.get("signature")),
        },
        "author": _rest_user(author),
        "committer": _rest_user(committer),
        "parents": [
            {"sha": parent.get("oid")}
            for parent in (commit.get("parents") or {}).get("nodes") or []
            if isinstance(parent, dict)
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
        prs_by_number = {
            pr["number"]: pr for pr in pull_requests if pr.get("number") is not None
        }
        # Chunks are read one at a time, as in ``GraphQLPullRequestCommentsEnricher``:
        # the queries are heavy, and a whole page of them at once (times the repos
        # being resynced) trips GitHub's secondary rate limits.
        for chunk in batched(prs_by_number, GRAPHQL_PRS_PER_COMMITS_QUERY):
            for number, commits in (await self._fetch_chunk(list(chunk))).items():
                prs_by_number[number]["__commits"] = commits

    async def _fetch_chunk(self, numbers: list[int]) -> dict[int, list[dict[str, Any]]]:
        try:
            return await self._read_chunk(numbers)
        except _FETCH_ERRORS as error:
            if _should_split_chunk(error) and len(numbers) > 1:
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
        """Read every commits page of ``numbers``.

        A failure on the first query is raised, so the caller can split the chunk.
        A failure on a follow-up page keeps the pull requests already read in full
        and drops only those still being paginated.
        """
        commits: dict[int, list[dict[str, Any]]] = {number: [] for number in numbers}
        cursors: dict[int, str | None] = {number: None for number in numbers}
        complete: dict[int, list[dict[str, Any]]] = {}
        first_query = True

        while cursors:
            try:
                repository = await self._query(cursors)
            except _FETCH_ERRORS:
                if first_query:
                    raise
                logger.warning(
                    f"[GraphQL] Failed to fetch further pull request commits for "
                    f"{self._organization}/{self._repo_name}#{list(cursors)}; "
                    f"leaving them without commits",
                    exc_info=True,
                )
                return complete
            first_query = False

            next_cursors: dict[int, str | None] = {}
            for number, cursor in cursors.items():
                pr_node = repository.get(required_checks_alias(number))
                if not isinstance(pr_node, dict):
                    continue

                connection = pr_node.get("commits") or {}
                page = [
                    map_graphql_commit(node["commit"])
                    for node in connection.get("nodes") or []
                    if isinstance(node, dict) and isinstance(node.get("commit"), dict)
                ]
                commits[number].extend(page)

                page_info = connection.get("pageInfo") or {}
                end_cursor = page_info.get("endCursor")
                if page_info.get("hasNextPage") and end_cursor:
                    if (
                        page
                        and len(commits[number]) < MAX_COMMITS_PER_PR
                        and end_cursor != cursor
                    ):
                        next_cursors[number] = end_cursor
                        continue
                    logger.warning(
                        f"[GraphQL] Stopped reading the commits of {self._organization}/"
                        f"{self._repo_name}#{number} after {len(commits[number])} "
                        "commit(s)"
                    )
                complete[number] = commits[number]
            cursors = next_cursors
        return complete

    async def _query(self, cursors: Mapping[int, str | None]) -> dict[str, Any]:
        """One query. For a single pull request, a ``GraphQLErrorGroup`` is retried
        with smaller pages of commits until none is left.

        A query for several pull requests is not: it is split by the caller anyway,
        and walking the page sizes at every level of the split multiplies the requests.
        """
        query = generate_pull_requests_commits_gql(cursors)
        page_size = PULL_REQUEST_COMMITS_PAGE_SIZE
        while True:
            try:
                return await self._send(query, cursors, page_size)
            except GraphQLErrorGroup:
                smaller = _smaller_page_size(page_size) if len(cursors) == 1 else None
                if smaller is None:
                    raise
                logger.warning(
                    f"[GraphQL] Pull request commits query failed at first={page_size}; "
                    f"retrying with first={smaller} for "
                    f"{self._organization}/{self._repo_name}#{list(cursors)}"
                )
                page_size = smaller

    async def _send(
        self, query: str, cursors: Mapping[int, str | None], page_size: int
    ) -> dict[str, Any]:
        variables = {"organization": self._organization, "repo": self._repo_name}
        payload = self._client.build_graphql_payload(
            query, variables, page_size=page_size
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
