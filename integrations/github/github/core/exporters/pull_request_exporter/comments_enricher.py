"""Attach ``__comments`` on GraphQL pull requests via separate comment queries."""

from itertools import batched
from typing import Any
from collections.abc import Sequence

from github.clients.http.graphql_client import GithubGraphQLClient
from github.core.exporters.pull_request_exporter.graphql_comment_mapping import (
    pull_request_comments_from_graphql_node,
)
from github.core.exporters.pull_request_exporter.graphql_pr_batch_fetch import (
    fetch_graphql_pr_batch_with_bisect,
)
from github.helpers.gql_queries import (
    generate_pull_requests_comments_gql,
    required_checks_alias,
)
from github.helpers.pull_request_comments import (
    ALL_PULL_REQUEST_COMMENT_TYPES,
    CommentType,
)

GRAPHQL_PRS_PER_COMMENTS_QUERY = 5


class GraphQLPullRequestCommentsEnricher:
    """Fetch PR comments with GraphQL only (not embedded in the list PR query)."""

    def __init__(
        self,
        client: GithubGraphQLClient,
        organization: str,
        repo_name: str,
    ) -> None:
        self._client = client
        self._organization = organization
        self._repo_name = repo_name

    async def enrich(
        self,
        pull_requests: list[dict[str, Any]],
        *,
        comment_types: Sequence[CommentType] | None,
        max_per_kind: int,
    ) -> None:
        selected = frozenset(comment_types or ALL_PULL_REQUEST_COMMENT_TYPES)
        if not selected or not pull_requests:
            return

        numbers = [pr["number"] for pr in pull_requests if pr.get("number") is not None]
        if not numbers:
            return

        chunks = [
            list(chunk) for chunk in batched(numbers, GRAPHQL_PRS_PER_COMMENTS_QUERY)
        ]
        comments_by_number: dict[int, list[dict[str, Any]]] = {}
        for chunk in chunks:
            comments_by_number.update(
                await self._fetch_chunk(list(chunk), selected, max_per_kind)
            )

        for pull_request in pull_requests:
            number = pull_request.get("number")
            if number is None:
                continue
            pull_request["__comments"] = comments_by_number.get(number, [])

    async def _fetch_chunk(
        self,
        numbers: list[int],
        comment_types: frozenset[CommentType],
        max_per_kind: int,
    ) -> dict[int, list[dict[str, Any]]]:
        return await fetch_graphql_pr_batch_with_bisect(
            numbers,
            organization=self._organization,
            repo_name=self._repo_name,
            query_label="Pull request comments",
            fetch=lambda batch: self._query(batch, comment_types, max_per_kind),
            on_failure=lambda batch: {number: [] for number in batch},
        )

    async def _query(
        self,
        numbers: list[int],
        comment_types: frozenset[CommentType],
        max_per_kind: int,
    ) -> dict[int, list[dict[str, Any]]]:
        payload = self._client.build_graphql_payload(
            generate_pull_requests_comments_gql(numbers, comment_types),
            {
                "organization": self._organization,
                "repo": self._repo_name,
                "commentLimit": max_per_kind,
            },
        )
        response = await self._client.send_api_request(
            self._client.base_url,
            method="POST",
            json_data=payload,
        )
        repository = (
            (response.get("data") or {}).get("repository") if response else None
        )
        if not isinstance(repository, dict):
            return {number: [] for number in numbers}

        result: dict[int, list[dict[str, Any]]] = {}
        for number in numbers:
            pr_node = repository.get(required_checks_alias(number))
            if not isinstance(pr_node, dict):
                result[number] = []
                continue
            result[number] = pull_request_comments_from_graphql_node(
                pr_node,
                repo_name=self._repo_name,
                pr_number=number,
                comment_types=comment_types,
                max_per_kind=max_per_kind,
            )
        return result
