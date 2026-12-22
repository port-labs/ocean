import asyncio
from typing import (
    Any,
    cast,
)
from collections.abc import Awaitable, Callable
from datetime import datetime

import httpx
from loguru import logger

from github.clients.http.graphql_client import (
    GithubGraphQLClient,
    GraphQLFallback,
)
from github.clients.http.rest_client import GithubRestClient
from github.core.exporters.abstract_exporter import AbstractGithubExporter
from github.core.options import (
    ListPullRequestOptions,
    PullRequestGraphQLOptions,
    SinglePullRequestOptions,
)
from github.helpers.exceptions import GraphQLClientError, GraphQLErrorGroup
from github.helpers.gql_queries import (
    ALL_OPTIONAL_PR_FIELD_NAMES,
    EXPENSIVE_PR_GRAPHQL_FIELD_TIERS,
    generate_list_pull_requests_gql,
    generate_pull_request_details_gql,
    resolve_excluded_pr_fields,
)
from github.helpers.utils import (
    enrich_with_organization,
    enrich_with_repository,
    parse_github_options,
    pop_required_checks_options,
)
from github.core.exporters.pull_request_exporter.required_checks import (
    is_eligible_for_required_checks_enrichment,
)
from github.core.exporters.pull_request_exporter.comments_enricher import (
    GraphQLPullRequestCommentsEnricher,
)
from github.core.exporters.pull_request_exporter.commits_enricher import (
    GraphQLPullRequestCommitsEnricher,
)
from github.core.exporters.pull_request_exporter.required_checks_enricher import (
    GraphQLRequiredChecksEnricher,
)
from github.core.exporters.pull_request_exporter.review_and_checks import (
    enrich_pull_requests_with_review_and_checks,
    flatten_graphql_review_and_checks,
)
from github.helpers.pull_request_comments import CommentType
from github.core.exporters.pull_request_exporter.utils import (
    attach_comments_to_pull_request,
    attach_commits_to_pull_request,
    enrich_pull_requests_with_comments,
    enrich_pull_requests_with_commits,
    paginate_closed_pull_requests,
)
from port_ocean.core.incremental.strategies import (
    ClientSideCutoffStrategy,
    paginate_with_strategy,
)
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

# PR date-field names as they appear in each API's response payload.
REST_CLOSED_AT_FIELD = "closed_at"
REST_UPDATED_AT_FIELD = "updated_at"
REST_SORT_BY_UPDATED = "updated"
REST_SORT_DIRECTION_DESC = "desc"
GRAPHQL_CLOSED_AT_FIELD = "closedAt"
GRAPHQL_UPDATED_AT_FIELD = "updatedAt"
GRAPHQL_ORDER_BY_UPDATED_AT = "UPDATED_AT"

OPEN_PULL_REQUEST_INCREMENTAL_REST = ClientSideCutoffStrategy(
    stop_field=REST_UPDATED_AT_FIELD,
    query_params={
        "sort": REST_SORT_BY_UPDATED,
        "direction": REST_SORT_DIRECTION_DESC,
    },
)
OPEN_PULL_REQUEST_INCREMENTAL_GRAPHQL = ClientSideCutoffStrategy(
    stop_field=GRAPHQL_UPDATED_AT_FIELD,
)
_UNRECOVERED_FIELD = object()


def _pop_comment_attach_options(
    options: dict[str, Any],
) -> tuple[bool, tuple[CommentType, ...] | None, int]:
    include_comments = bool(options.pop("include_comments", False))
    raw_types = options.pop("comment_types", None)
    max_comments = int(options.pop("max_comments", 50) or 50)
    if not raw_types:
        return include_comments, None, max_comments
    return (
        include_comments,
        tuple(cast(CommentType, item) for item in raw_types),
        max_comments,
    )


class RestPullRequestExporter(AbstractGithubExporter[GithubRestClient]):
    async def get_resource[ExporterOptionsT: SinglePullRequestOptions](
        self,
        options: ExporterOptionsT,
    ) -> RAW_ITEM | None:
        options_dict = dict(options)
        # Required checks status needs GraphQL: the REST exporter has nothing to do with it.
        pop_required_checks_options(options_dict)
        include_comments, comment_types, _max_comments = _pop_comment_attach_options(
            options_dict
        )
        include_review_and_check_status = bool(
            options_dict.pop("include_review_and_check_status", False)
        )
        repo_name, organization, params = parse_github_options(options_dict)
        pr_number = params["pr_number"]

        endpoint = (
            f"{self.client.base_url}/repos/{organization}/{repo_name}/pulls/{pr_number}"
        )
        response = await self.client.send_api_request(endpoint)
        if not response:
            logger.warning(
                f"No pull request found with number: {pr_number} in repository: {repo_name} from {organization}"
            )
            return None

        logger.debug(
            f"[Rest] Fetched pull request with identifier: {repo_name}/{pr_number} from {organization}"
        )

        pull_request = enrich_with_organization(
            enrich_with_repository(response, cast(str, repo_name)), organization
        )
        if include_comments:
            pull_request = await attach_comments_to_pull_request(
                self.client,
                pull_request,
                organization=organization,
                comment_types=comment_types,
            )
        if options.get("include_commits"):
            pull_request = await attach_commits_to_pull_request(
                self.client, pull_request, organization=organization
            )
        if include_review_and_check_status:
            pull_request = (
                await enrich_pull_requests_with_review_and_checks(
                    [pull_request],
                    organization=organization,
                    repo_name=cast(str, repo_name),
                )
            )[0]
        return pull_request

    async def get_paginated_resources[ExporterOptionsT: ListPullRequestOptions](
        self, options: ExporterOptionsT
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        """Get all pull requests in the organization's repositories with pagination."""

        options_dict = dict(options)
        include_required_checks, _ = pop_required_checks_options(options_dict)
        if include_required_checks:
            logger.warning(
                "includeRequiredChecksStatus is only supported with api: graphql; "
                "required_checks_* fields will not be set for pull requests fetched "
                "with the rest api"
            )
        include_comments, comment_types, _max_comments = _pop_comment_attach_options(
            options_dict
        )
        include_review_and_check_status = bool(
            options_dict.pop("include_review_and_check_status", False)
        )
        repo_name, organization, extras = parse_github_options(options_dict)
        states = extras["states"]
        max_results = extras["max_results"]
        incremental_cursor = extras.pop("incremental_cursor", None)
        updated_after = extras.get("updated_after")
        closed_after = extras.get("closed_after")

        logger.info(
            f"[Rest] Starting pull request export for repository {repo_name} from {organization}"
        )

        if "open" in states:
            logger.info(
                f"[Rest] Fetching open PRs with rest api from {organization}/{repo_name}"
            )
            async for open_batch in self._fetch_open_pull_requests(
                organization, cast(str, repo_name), incremental_cursor
            ):
                batch = open_batch
                if include_comments:
                    batch = await enrich_pull_requests_with_comments(
                        self.client,
                        batch,
                        organization=organization,
                        comment_types=comment_types,
                    )
                if options.get("include_commits"):
                    batch = await enrich_pull_requests_with_commits(
                        self.client, batch, organization=organization
                    )
                if include_review_and_check_status:
                    batch = await enrich_pull_requests_with_review_and_checks(
                        batch,
                        organization=organization,
                        repo_name=cast(str, repo_name),
                    )
                yield batch

        if "closed" in states:
            logger.info(
                f"[Rest] Fetching closed PRs with rest api from {organization}/{repo_name}"
            )
            async for closed_batch in self._fetch_closed_pull_requests(
                organization,
                cast(str, repo_name),
                None if incremental_cursor is not None else max_results,
                updated_after,
                None if incremental_cursor is not None else closed_after,
            ):
                batch = closed_batch
                if include_comments:
                    batch = await enrich_pull_requests_with_comments(
                        self.client,
                        batch,
                        organization=organization,
                        comment_types=comment_types,
                    )
                if options.get("include_commits"):
                    batch = await enrich_pull_requests_with_commits(
                        self.client, batch, organization=organization
                    )
                if include_review_and_check_status:
                    batch = await enrich_pull_requests_with_review_and_checks(
                        batch,
                        organization=organization,
                        repo_name=cast(str, repo_name),
                    )
                yield batch

    def _build_pull_request_paginated_endpoint(
        self, organization: str, repo_name: str
    ) -> str:
        return f"{self.client.base_url}/repos/{organization}/{repo_name}/pulls"

    async def _fetch_open_pull_requests(
        self,
        organization: str,
        repo_name: str,
        incremental_cursor: datetime | None = None,
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        endpoint = self._build_pull_request_paginated_endpoint(organization, repo_name)
        request_params = OPEN_PULL_REQUEST_INCREMENTAL_REST.merge_params(
            {"state": "open"}, incremental_cursor
        )

        async for pull_requests in paginate_with_strategy(
            self.client.send_paginated_request(endpoint, request_params),
            cursor=incremental_cursor,
            strategy=OPEN_PULL_REQUEST_INCREMENTAL_REST,
        ):
            logger.info(
                f"[Rest] Fetched batch of {len(pull_requests)} open pull requests from repository {repo_name} from {organization}"
            )
            batch = [
                enrich_with_organization(
                    enrich_with_repository(pr, repo_name), organization
                )
                for pr in pull_requests
            ]
            yield batch

    async def _fetch_closed_pull_requests(
        self,
        organization: str,
        repo_name: str,
        max_results: int | None,
        updated_after: datetime | None,
        closed_after: datetime | None,
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        endpoint = self._build_pull_request_paginated_endpoint(organization, repo_name)
        params = {
            "state": "closed",
            "sort": REST_SORT_BY_UPDATED,
            "direction": REST_SORT_DIRECTION_DESC,
        }

        logger.info(
            f"[Rest] Starting fetch for closed pull requests of repository {repo_name} "
            f"from {organization} with max_results={max_results}"
        )

        cutoff, include_field = (
            (closed_after, REST_CLOSED_AT_FIELD)
            if closed_after is not None
            else (updated_after, REST_UPDATED_AT_FIELD)
        )

        def enrich(pr: dict[str, Any]) -> dict[str, Any]:
            return enrich_with_organization(
                enrich_with_repository(pr, repo_name), organization
            )

        async for batch in paginate_closed_pull_requests(
            self.client.send_paginated_request(endpoint, params),
            enrich=enrich,
            max_results=max_results,
            cutoff=cutoff,
            include_field=include_field,
            stop_field=REST_UPDATED_AT_FIELD,
            log_prefix="[Rest]",
            repo_name=repo_name,
            organization=organization,
        ):
            yield batch


class GraphQLPullRequestExporter(AbstractGithubExporter[GithubGraphQLClient]):
    async def get_resource[ExporterOptionsT: SinglePullRequestOptions](
        self, options: ExporterOptionsT
    ) -> RAW_ITEM | None:
        options_dict = dict(options)
        include_comments, comment_types, max_comments = _pop_comment_attach_options(
            options_dict
        )
        repo_name, organization, params = parse_github_options(options_dict)
        pr_number: int = params["pr_number"]
        repo = params["repo"]
        pr_gql_options = PullRequestGraphQLOptions(**params)

        variables = {
            "organization": organization,
            "repo": repo_name,
            "prNumber": pr_number,
        }
        payload = self.client.build_graphql_payload(
            generate_pull_request_details_gql(pr_gql_options),
            variables,
        )

        logger.info(f"[GraphQL] Fetching PR {organization}/{repo_name}#{pr_number}")
        response = await self.client.send_api_request(
            self.client.base_url,
            method="POST",
            json_data=payload,
        )

        if not response:
            logger.warning(
                f"[GraphQL] PR {organization}/{repo_name}#{pr_number} not found"
            )
            return None

        repository = (response.get("data") or {}).get("repository")
        pr_node = (
            repository.get("pullRequest") if isinstance(repository, dict) else None
        )
        if not pr_node:
            logger.warning(
                f"[GraphQL] PR {organization}/{repo_name}#{pr_number} not found"
            )
            return None

        pull_request = self._normalize_pr_node(
            pr_node,
            repo,
            organization,
            gql_options=pr_gql_options,
        )
        if (
            pr_gql_options.include_required_checks_status
            and is_eligible_for_required_checks_enrichment(pull_request)
        ):
            await GraphQLRequiredChecksEnricher(
                self.client,
                organization,
                cast(str, repo_name),
                pr_gql_options.excluded_required_checks,
            ).enrich([pull_request])
        if include_comments:
            await GraphQLPullRequestCommentsEnricher(
                self.client, organization, cast(str, repo_name)
            ).enrich(
                [pull_request],
                comment_types=comment_types,
                max_per_kind=max_comments,
            )
        if options.get("include_commits"):
            await GraphQLPullRequestCommitsEnricher(
                self.client, organization, cast(str, repo_name)
            ).enrich([pull_request])
        return pull_request

    async def get_paginated_resources[self, ExporterOptionsT: ListPullRequestOptions](
        self, options: ExporterOptionsT
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        options_dict = dict(options)
        include_comments, comment_types, max_comments = _pop_comment_attach_options(
            options_dict
        )
        _, organization, extras = parse_github_options(options_dict)
        states = extras["states"]
        max_results = extras["max_results"]
        incremental_cursor = extras.pop("incremental_cursor", None)
        updated_after = extras.get("updated_after")
        closed_after = extras.get("closed_after")
        repo = extras["repo"]
        repo_name = repo["name"]
        pr_gql_options = PullRequestGraphQLOptions(**extras)

        if "open" in states:
            logger.info(
                f"[GraphQL] Fetching open PRs with graphql api from {organization}/{repo_name}"
            )
            async for batch in self._fetch_open_pull_requests(
                organization,
                repo,
                pr_gql_options,
                incremental_cursor,
            ):
                if pr_gql_options.include_required_checks_status:
                    await GraphQLRequiredChecksEnricher(
                        self.client,
                        organization,
                        repo_name,
                        pr_gql_options.excluded_required_checks,
                    ).enrich(batch)
                if include_comments:
                    await GraphQLPullRequestCommentsEnricher(
                        self.client, organization, repo_name
                    ).enrich(
                        batch,
                        comment_types=comment_types,
                        max_per_kind=max_comments,
                    )
                if options.get("include_commits"):
                    await GraphQLPullRequestCommitsEnricher(
                        self.client, organization, repo_name
                    ).enrich(batch)
                yield batch

        if "closed" in states:
            logger.info(
                f"[GraphQL] Fetching closed PRs from {organization}/{repo_name}"
            )
            async for batch in self._fetch_closed_pull_requests(
                organization,
                repo,
                None if incremental_cursor is not None else max_results,
                updated_after,
                None if incremental_cursor is not None else closed_after,
                pr_gql_options,
            ):
                if include_comments:
                    await GraphQLPullRequestCommentsEnricher(
                        self.client, organization, repo_name
                    ).enrich(
                        batch,
                        comment_types=comment_types,
                        max_per_kind=max_comments,
                    )
                if options.get("include_commits"):
                    await GraphQLPullRequestCommitsEnricher(
                        self.client, organization, repo_name
                    ).enrich(batch)
                yield batch

    def _build_pr_queries(
        self,
        organization: str,
        repo_name: str,
        pr_gql_options: PullRequestGraphQLOptions,
        order_by_field: str = "CREATED_AT",
    ) -> tuple[str, list[GraphQLFallback]]:
        """The primary list query plus progressively lighter fallbacks for it.

        Walks ``EXPENSIVE_PR_GRAPHQL_FIELD_TIERS`` in order, each fallback dropping
        the next tier on top of all previous ones. A tier that removes nothing new
        (its fields are already excluded) is skipped so no retry repeats the
        previous attempt's query. Each fallback carries an enricher that backfills
        the fields it drops beyond the user's own exclusions, per-PR.
        """
        primary = generate_list_pull_requests_gql(
            pr_gql_options, order_by_field=order_by_field
        )
        user_excluded = resolve_excluded_pr_fields(pr_gql_options)
        excluded = set(user_excluded)
        fallbacks: list[GraphQLFallback] = []
        for tier in EXPENSIVE_PR_GRAPHQL_FIELD_TIERS:
            if excluded.issuperset(tier):
                continue
            excluded.update(tier)
            stripped_fields = sorted(excluded - user_excluded)
            fallbacks.append(
                GraphQLFallback(
                    query=generate_list_pull_requests_gql(
                        pr_gql_options,
                        order_by_field=order_by_field,
                        extra_excluded_fields=excluded,
                    ),
                    enrich=self._make_field_backfiller(
                        organization, repo_name, pr_gql_options, stripped_fields
                    ),
                )
            )
        return primary, fallbacks

    def _make_field_backfiller(
        self,
        organization: str,
        repo_name: str,
        pr_gql_options: PullRequestGraphQLOptions,
        stripped_fields: list[str],
    ) -> Callable[[list[dict[str, Any]]], Awaitable[list[dict[str, Any]]]]:
        """Build an enricher that refills ``stripped_fields`` on each PR node.

        The single-field queries depend only on the field, so they're built once
        here and reused across every PR the enricher sees.
        """
        field_queries = {
            field: generate_pull_request_details_gql(
                pr_gql_options,
                extra_excluded_fields=[
                    f for f in ALL_OPTIONAL_PR_FIELD_NAMES if f != field
                ],
                include_required_fields=False,
            )
            for field in stripped_fields
        }

        async def backfill(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
            for node in nodes:
                await self._backfill_pr_node_fields(
                    node, field_queries, organization, repo_name
                )
            return nodes

        return backfill

    async def _backfill_pr_node_fields(
        self,
        node: dict[str, Any],
        field_queries: dict[str, str],
        organization: str,
        repo_name: str,
    ) -> None:
        """Fetch each dropped field on its own single-PR query and merge it back.

        One field per query so an individually-too-expensive field fails in
        isolation, leaving the rest of the PR intact.
        """
        pr_number = node.get("number")
        if pr_number is None or not field_queries:
            return

        fields = list(field_queries)
        values = await asyncio.gather(
            *(
                self._fetch_single_pr_field(
                    field, field_queries[field], organization, repo_name, pr_number
                )
                for field in fields
            )
        )
        failed = [
            field for field, value in zip(fields, values) if value is _UNRECOVERED_FIELD
        ]
        for field, value in zip(fields, values):
            if value is not _UNRECOVERED_FIELD:
                node[field] = value
        if failed:
            logger.warning(
                f"[GraphQL] Could not backfill {len(failed)} field(s) for PR "
                f"{organization}/{repo_name}#{pr_number}: {failed}"
            )

    async def _fetch_single_pr_field(
        self,
        field: str,
        query: str,
        organization: str,
        repo_name: str,
        pr_number: int,
    ) -> Any:
        """Fetch one PR field; returns its value, or ``_UNRECOVERED_FIELD`` on failure."""
        payload = self.client.build_graphql_payload(
            query,
            {"organization": organization, "repo": repo_name, "prNumber": pr_number},
        )
        try:
            response = await self.client.send_api_request(
                self.client.base_url, method="POST", json_data=payload
            )
        except (httpx.HTTPStatusError, GraphQLErrorGroup, GraphQLClientError) as exc:
            logger.warning(
                f"[GraphQL] Failed to backfill '{field}' for PR "
                f"{organization}/{repo_name}#{pr_number}: {exc}"
            )
            return _UNRECOVERED_FIELD

        pr = (response.get("data") or {}).get("repository", {}).get("pullRequest")
        if pr is not None and field in pr:
            return pr[field]
        return _UNRECOVERED_FIELD

    async def _fetch_open_pull_requests(
        self,
        organization: str,
        repo: dict[str, Any],
        pr_gql_options: PullRequestGraphQLOptions,
        incremental_cursor: datetime | None = None,
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        repo_name = repo["name"]
        order_by_field = (
            GRAPHQL_ORDER_BY_UPDATED_AT
            if incremental_cursor is not None
            else "CREATED_AT"
        )
        variables = {
            "organization": organization,
            "repo": repo_name,
            "states": ["OPEN"],
            "__path": "repository.pullRequests",
        }

        logger.info(f"[GraphQL] Fetching open PRs from {organization}/{repo_name}")

        primary_query, fallbacks = self._build_pr_queries(
            organization, repo_name, pr_gql_options, order_by_field
        )

        accumulated_excluded: set[str] = set(pr_gql_options.exclude_graphql_fields)

        async def regenerate_open_pr_query(forbidden_fields: set[str]) -> str:
            nonlocal accumulated_excluded
            accumulated_excluded.update(forbidden_fields)
            updated_options = pr_gql_options.copy(
                update={"exclude_graphql_fields": sorted(accumulated_excluded)}
            )
            new_query, _ = self._build_pr_queries(
                organization, repo_name, updated_options, order_by_field
            )
            return new_query

        async for pr_nodes in paginate_with_strategy(
            self.client.send_paginated_request(
                primary_query,
                variables,
                fallbacks=fallbacks,
                regenerate_query=regenerate_open_pr_query,
            ),
            cursor=incremental_cursor,
            strategy=OPEN_PULL_REQUEST_INCREMENTAL_GRAPHQL,
        ):
            if not pr_nodes:
                continue

            batch = [
                self._normalize_pr_node(
                    pr_node,
                    repo,
                    organization,
                    gql_options=pr_gql_options,
                )
                for pr_node in pr_nodes
            ]

            logger.info(
                f"[GraphQL] Yielding open PRs batch of {len(batch)} from {organization}/{repo_name}"
            )
            yield batch

    async def _fetch_closed_pull_requests(
        self,
        organization: str,
        repo: dict[str, Any],
        max_results: int | None,
        updated_after: datetime | None,
        closed_after: datetime | None,
        pr_gql_options: PullRequestGraphQLOptions,
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        repo_name = repo["name"]
        variables = {
            "organization": organization,
            "repo": repo_name,
            "states": ["CLOSED", "MERGED"],
            "__path": "repository.pullRequests",
        }

        logger.info(f"[GraphQL] Fetching closed PRs from {organization}/{repo_name}")

        cutoff, include_field = (
            (closed_after, GRAPHQL_CLOSED_AT_FIELD)
            if closed_after is not None
            else (updated_after, GRAPHQL_UPDATED_AT_FIELD)
        )

        def enrich(pr: dict[str, Any]) -> dict[str, Any]:
            return self._normalize_pr_node(
                pr, repo, organization, gql_options=pr_gql_options
            )

        primary_query, fallbacks = self._build_pr_queries(
            organization, repo_name, pr_gql_options, GRAPHQL_ORDER_BY_UPDATED_AT
        )

        accumulated_excluded_closed: set[str] = set(
            pr_gql_options.exclude_graphql_fields
        )

        async def regenerate_closed_pr_query(forbidden_fields: set[str]) -> str:
            nonlocal accumulated_excluded_closed
            accumulated_excluded_closed.update(forbidden_fields)
            updated_options = pr_gql_options.copy(
                update={"exclude_graphql_fields": sorted(accumulated_excluded_closed)}
            )
            new_query, _ = self._build_pr_queries(
                organization, repo_name, updated_options, GRAPHQL_ORDER_BY_UPDATED_AT
            )
            return new_query

        async for batch in paginate_closed_pull_requests(
            self.client.send_paginated_request(
                primary_query,
                variables,
                fallbacks=fallbacks,
                regenerate_query=regenerate_closed_pr_query,
            ),
            enrich=enrich,
            max_results=max_results,
            cutoff=cutoff,
            include_field=include_field,
            stop_field=GRAPHQL_UPDATED_AT_FIELD,
            log_prefix="[GraphQL]",
            repo_name=repo_name,
            organization=organization,
        ):
            yield batch

    def _normalize_pr_node(
        self,
        pr_node: dict[str, Any],
        repo: dict[str, Any],
        organization: str,
        gql_options: PullRequestGraphQLOptions | None = None,
    ) -> dict[str, Any]:
        """Centralized normalization — used by ALL code paths."""

        opts = gql_options or PullRequestGraphQLOptions()
        normalized = {**pr_node}

        if "assignees" in pr_node:
            normalized["assignees"] = pr_node["assignees"].get("nodes", [])

        if "reviewRequests" in pr_node:
            normalized["reviewRequests"] = pr_node["reviewRequests"].get("nodes", [])
            normalized["requested_reviewers"] = self._extract_requested_reviewers(
                pr_node
            )

        if "labels" in pr_node:
            normalized["labels"] = pr_node["labels"].get("nodes", [])

        if "comments" in pr_node:
            normalized["comments"] = pr_node["comments"].get("totalCount")

        if "reviewThreads" in pr_node:
            normalized["review_comments"] = pr_node["reviewThreads"].get("totalCount")

        if "commits" in pr_node:
            normalized["commits"] = pr_node["commits"].get("totalCount")

        if "state" in pr_node:
            normalized["state"] = pr_node["state"].lower() if pr_node["state"] else None

        if "mergeStateStatus" in pr_node:
            normalized["mergeable_state"] = (
                pr_node["mergeStateStatus"].lower()
                if pr_node["mergeStateStatus"]
                else None
            )

        if "mergeable" in pr_node:
            normalized["mergeable"] = pr_node["mergeable"] == "MERGEABLE"

        if opts.include_review_and_check_status:
            flatten_graphql_review_and_checks(normalized)

        if opts.enrich_with_first_commit:
            self._enrich_with_first_commit(normalized, pr_node)

        return enrich_with_organization(
            enrich_with_repository(normalized, repo["name"], repo=repo), organization
        )

    def _enrich_with_first_commit(
        self,
        normalized: dict[str, Any],
        pr_node: dict[str, Any],
    ) -> None:
        """Enrich normalized pull request response with data about the first commit."""
        commit_nodes = pr_node["commits"].get("nodes") or []
        if commit_nodes and len(commit_nodes) > 0:
            normalized["firstCommit"] = commit_nodes[0].get("commit") or {}

    def _extract_requested_reviewers(
        self, pr_node: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """Extract both users and teams from reviewRequests."""
        reviewers = []
        nodes = pr_node.get("reviewRequests", {}).get("nodes", [])
        for node in nodes:
            reviewer = node["requestedReviewer"]
            typ = reviewer["__typename"]

            if not reviewer:
                continue
            if typ == "User":
                reviewers.append({"login": reviewer["login"], "type": typ})
            elif typ == "Team":
                reviewers.append(
                    {"name": reviewer["name"], "slug": reviewer["slug"], "type": typ}
                )
        return reviewers
