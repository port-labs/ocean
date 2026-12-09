"""Attach review_decision and checks_status via batched GraphQL (REST list path)."""

from itertools import batched
from typing import Any

from github.clients.http.graphql_client import GithubGraphQLClient
from github.core.exporters.pull_request_exporter.graphql_pr_batch_fetch import (
    fetch_graphql_pr_batch_with_bisect,
)
from github.core.exporters.pull_request_exporter.review_and_checks import (
    flatten_graphql_review_and_checks,
)
from github.helpers.gql_queries import (
    generate_pull_requests_review_and_checks_gql,
    required_checks_alias,
)

GRAPHQL_PRS_PER_QUERY = 25


class GraphQLReviewAndChecksEnricher:
    """Fetch reviewDecision and statusCheckRollup in aliased batches."""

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
        numbers = [pr["number"] for pr in pull_requests if pr.get("number") is not None]
        if not numbers:
            return

        chunks = [list(chunk) for chunk in batched(numbers, GRAPHQL_PRS_PER_QUERY)]
        fields_by_number: dict[int, dict[str, Any]] = {}
        for chunk in chunks:
            fields_by_number.update(await self._fetch_chunk(chunk))

        for pull_request in pull_requests:
            number = pull_request.get("number")
            if number is None:
                continue
            node = fields_by_number.get(number)
            if not node:
                continue
            flatten_graphql_review_and_checks(node)
            pull_request["review_decision"] = node.get("review_decision")
            pull_request["checks_status"] = node.get("checks_status")

    async def _fetch_chunk(self, numbers: list[int]) -> dict[int, dict[str, Any]]:
        return await fetch_graphql_pr_batch_with_bisect(
            numbers,
            organization=self._organization,
            repo_name=self._repo_name,
            query_label="Review/check status",
            fetch=self._query,
            on_failure=lambda _numbers: {},
        )

    async def _query(self, numbers: list[int]) -> dict[int, dict[str, Any]]:
        payload = self._client.build_graphql_payload(
            generate_pull_requests_review_and_checks_gql(numbers),
            {"organization": self._organization, "repo": self._repo_name},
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
            return {}

        result: dict[int, dict[str, Any]] = {}
        for number in numbers:
            pr_node = repository.get(required_checks_alias(number))
            if isinstance(pr_node, dict):
                result[number] = dict(pr_node)
        return result
