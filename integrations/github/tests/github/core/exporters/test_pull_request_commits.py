import asyncio
from typing import Any
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from github.clients.http.graphql_client import GithubGraphQLClient
from github.clients.http.rest_client import GithubRestClient
from github.core.exporters.pull_request_exporter.commits_enricher import (
    GraphQLPullRequestCommitsEnricher,
    map_graphql_commit,
)
from github.core.exporters.pull_request_exporter.core import (
    GraphQLPullRequestExporter,
    RestPullRequestExporter,
)
from github.core.exporters.pull_request_exporter.utils import (
    attach_commits_to_pull_request,
    enrich_pull_requests_with_commits,
)
from github.core.options import ListPullRequestOptions, SinglePullRequestOptions
from github.helpers.exceptions import (
    GraphQLClientError,
    GraphQLErrorGroup,
    GraphQLForbiddenFieldError,
)


def _async_batches(
    *batches: list[dict[str, Any]],
) -> AsyncGenerator[list[dict[str, Any]], None]:
    async def generator() -> AsyncGenerator[list[dict[str, Any]], None]:
        for batch in batches:
            yield batch

    return generator()


def _rest_commit(sha: str, *parents: str) -> dict[str, Any]:
    return {
        "sha": sha,
        "commit": {"author": {"name": "Dev", "email": "dev@example.com"}},
        "author": {"login": "dev", "type": "User"},
        "parents": [{"sha": parent} for parent in parents],
    }


def _graphql_user(login: str) -> dict[str, Any]:
    return {
        "login": login,
        "databaseId": 42,
        "id": f"U_{login}",
        "avatarUrl": f"https://avatars.githubusercontent.com/{login}",
        "url": f"https://github.com/{login}",
    }


def _graphql_commit_node(oid: str, login: str | None = "dev") -> dict[str, Any]:
    return {
        "commit": {
            "id": f"C_{oid}",
            "oid": oid,
            "url": f"https://github.com/test-org/repo1/commit/{oid}",
            "message": f"commit {oid}",
            "tree": {"oid": f"t_{oid}"},
            "signature": {"isValid": True, "state": "VALID"},
            "author": {
                "name": "Dev",
                "email": "dev@example.com",
                "date": "2026-10-01T00:00:00Z",
                "user": _graphql_user(login) if login else None,
            },
            "committer": {
                "name": "GitHub",
                "email": "noreply@github.com",
                "date": "2026-10-01T00:00:01Z",
                "user": None,
            },
            "parents": {"nodes": [{"oid": "p1"}]},
        }
    }


def _graphql_pr_node(
    number: int,
    oids: list[str],
    *,
    end_cursor: str | None = None,
) -> dict[str, Any]:
    return {
        "number": number,
        "commits": {
            "pageInfo": {
                "hasNextPage": end_cursor is not None,
                "endCursor": end_cursor,
            },
            "nodes": [_graphql_commit_node(oid) for oid in oids],
        },
    }


def _graphql_response(pr_nodes: dict[int, dict[str, Any]]) -> dict[str, Any]:
    return {
        "data": {
            "repository": {f"pr_{number}": node for number, node in pr_nodes.items()}
        }
    }


@pytest.mark.asyncio
class TestRestPullRequestCommits:
    async def test_attach_commits_collects_every_page_in_order(
        self, rest_client: GithubRestClient
    ) -> None:
        pull_request = {"id": 700, "number": 7, "__repository": "repo1"}
        first, second = _rest_commit("a1"), _rest_commit("b2", "a1")

        with patch.object(
            rest_client,
            "send_paginated_request",
            return_value=_async_batches([first], [second]),
        ) as mock_request:
            enriched = await attach_commits_to_pull_request(
                rest_client, pull_request, organization="test-org"
            )

        assert enriched["__commits"] == [first, second]
        assert "__commits" not in pull_request
        assert mock_request.call_args.args[0].endswith(
            "/repos/test-org/repo1/pulls/7/commits"
        )
        # A default-ignored 403/404 must raise, not end the pagination as no commits.
        assert mock_request.call_args.kwargs["ignore_default_errors"] is False

    async def test_attach_commits_sets_empty_list_without_commits(
        self, rest_client: GithubRestClient
    ) -> None:
        pull_request = {"id": 700, "number": 7, "__repository": "repo1"}

        with patch.object(
            rest_client, "send_paginated_request", return_value=_async_batches([])
        ):
            enriched = await attach_commits_to_pull_request(
                rest_client, pull_request, organization="test-org"
            )

        assert enriched["__commits"] == []

    async def test_attach_commits_skips_pull_request_without_repository(
        self, rest_client: GithubRestClient
    ) -> None:
        pull_request = {"id": 700, "number": 7}

        with patch.object(rest_client, "send_paginated_request") as mock_request:
            enriched = await attach_commits_to_pull_request(
                rest_client, pull_request, organization="test-org"
            )

        assert enriched is pull_request
        mock_request.assert_not_called()

    async def test_attach_commits_leaves_pull_request_unset_on_error(
        self, rest_client: GithubRestClient
    ) -> None:
        pull_request = {"id": 700, "number": 7, "__repository": "repo1"}

        async def failing() -> AsyncGenerator[list[dict[str, Any]], None]:
            yield [_rest_commit("a1")]
            raise httpx.HTTPStatusError(
                "boom",
                request=httpx.Request("GET", "https://api.github.com"),
                response=httpx.Response(502),
            )

        with patch.object(
            rest_client, "send_paginated_request", return_value=failing()
        ):
            enriched = await attach_commits_to_pull_request(
                rest_client, pull_request, organization="test-org"
            )

        assert enriched is pull_request
        assert "__commits" not in enriched

    async def test_enrich_keeps_other_pull_requests_when_one_fails(
        self, rest_client: GithubRestClient
    ) -> None:
        def mock_paginated(
            url: str,
            params: dict[str, Any] | None = None,
            ignore_default_errors: bool = True,
        ) -> AsyncGenerator[list[dict[str, Any]], None]:
            if url.split("/")[-2] == "8":
                raise httpx.ConnectError("boom")
            return _async_batches([_rest_commit("a1")])

        with patch.object(
            rest_client, "send_paginated_request", side_effect=mock_paginated
        ):
            enriched = await enrich_pull_requests_with_commits(
                rest_client,
                [
                    {"number": 7, "__repository": "repo1"},
                    {"number": 8, "__repository": "repo1"},
                ],
                organization="test-org",
            )

        assert enriched[0]["__commits"][0]["sha"] == "a1"
        assert "__commits" not in enriched[1]

    async def test_enrich_attaches_each_pull_requests_own_commits(
        self, rest_client: GithubRestClient
    ) -> None:
        commits_by_pr = {"7": [_rest_commit("a1")], "8": [_rest_commit("c3")]}

        def mock_paginated(
            url: str,
            params: dict[str, Any] | None = None,
            ignore_default_errors: bool = True,
        ) -> AsyncGenerator[list[dict[str, Any]], None]:
            return _async_batches(commits_by_pr[url.split("/")[-2]])

        with patch.object(
            rest_client, "send_paginated_request", side_effect=mock_paginated
        ):
            enriched = await enrich_pull_requests_with_commits(
                rest_client,
                [
                    {"number": 7, "__repository": "repo1"},
                    {"number": 8, "__repository": "repo1"},
                ],
                organization="test-org",
            )

        assert [pr["__commits"][0]["sha"] for pr in enriched] == ["a1", "c3"]

    async def test_get_resource_attaches_commits_when_requested(
        self, rest_client: GithubRestClient
    ) -> None:
        commit = _rest_commit("a1")

        with (
            patch.object(
                rest_client,
                "send_api_request",
                new=AsyncMock(return_value={"id": 700, "number": 7}),
            ),
            patch.object(
                rest_client,
                "send_paginated_request",
                return_value=_async_batches([commit]),
            ),
        ):
            pull_request = await RestPullRequestExporter(rest_client).get_resource(
                SinglePullRequestOptions(
                    organization="test-org",
                    repo_name="repo1",
                    pr_number=7,
                    include_commits=True,
                )
            )

        assert pull_request is not None
        assert pull_request["__commits"] == [commit]

    async def test_get_resource_skips_commits_by_default(
        self, rest_client: GithubRestClient
    ) -> None:
        with (
            patch.object(
                rest_client,
                "send_api_request",
                new=AsyncMock(return_value={"id": 700, "number": 7}),
            ),
            patch.object(rest_client, "send_paginated_request") as mock_request,
        ):
            pull_request = await RestPullRequestExporter(rest_client).get_resource(
                SinglePullRequestOptions(
                    organization="test-org", repo_name="repo1", pr_number=7
                )
            )

        assert pull_request is not None
        assert "__commits" not in pull_request
        mock_request.assert_not_called()


def test_map_graphql_commit_matches_rest_shape() -> None:
    mapped = map_graphql_commit(_graphql_commit_node("a1")["commit"])

    assert mapped == {
        "sha": "a1",
        "node_id": "C_a1",
        "html_url": "https://github.com/test-org/repo1/commit/a1",
        "commit": {
            "author": {
                "name": "Dev",
                "email": "dev@example.com",
                "date": "2026-10-01T00:00:00Z",
                "user": _graphql_user("dev"),
            },
            "committer": {
                "name": "GitHub",
                "email": "noreply@github.com",
                "date": "2026-10-01T00:00:01Z",
                "user": None,
            },
            "message": "commit a1",
            "tree": {"sha": "t_a1"},
            "verification": {"verified": True, "reason": "valid"},
        },
        "author": {
            "login": "dev",
            "id": 42,
            "node_id": "U_dev",
            "avatar_url": "https://avatars.githubusercontent.com/dev",
            "html_url": "https://github.com/dev",
            "type": "User",
        },
        "committer": None,
        "parents": [{"sha": "p1"}],
    }


def test_map_graphql_commit_skips_null_parents() -> None:
    node = _graphql_commit_node("a1")["commit"]
    node["parents"] = {"nodes": [None, {"oid": "p2"}]}

    assert map_graphql_commit(node)["parents"] == [{"sha": "p2"}]


@pytest.mark.parametrize(
    ("state", "reason"),
    [
        ("VALID", "valid"),
        ("MALFORMED_SIG", "malformed_signature"),
        ("UNKNOWN_SIG_TYPE", "unknown_signature_type"),
    ],
)
def test_map_graphql_commit_signature_reason_matches_rest(
    state: str, reason: str
) -> None:
    node = _graphql_commit_node("a1")["commit"]
    node["signature"] = {"isValid": state == "VALID", "state": state}

    assert map_graphql_commit(node)["commit"]["verification"]["reason"] == reason


def test_map_graphql_commit_unsigned_and_linked_committer() -> None:
    node = _graphql_commit_node("a1")["commit"]
    node["signature"] = None
    node["committer"]["user"] = _graphql_user("merger")

    mapped = map_graphql_commit(node)

    assert mapped["commit"]["verification"] == {
        "verified": False,
        "reason": "unsigned",
    }
    assert mapped["committer"]["login"] == "merger"


def test_map_graphql_commit_without_linked_user_has_null_author() -> None:
    mapped = map_graphql_commit(_graphql_commit_node("a1", login=None)["commit"])

    assert mapped["author"] is None
    assert mapped["commit"]["author"]["email"] == "dev@example.com"


@pytest.mark.asyncio
class TestGraphQLPullRequestCommitsEnricher:
    async def test_follows_commits_cursor_of_long_pull_requests(
        self, graphql_client: GithubGraphQLClient
    ) -> None:
        responses = [
            _graphql_response(
                {
                    7: _graphql_pr_node(7, ["a1"], end_cursor="cursor-1"),
                    8: _graphql_pr_node(8, ["c3"]),
                }
            ),
            _graphql_response({7: _graphql_pr_node(7, ["b2"])}),
        ]
        pull_requests: list[dict[str, Any]] = [{"number": 7}, {"number": 8}]

        with patch.object(
            graphql_client, "send_api_request", new=AsyncMock(side_effect=responses)
        ) as mock_request:
            await GraphQLPullRequestCommitsEnricher(
                graphql_client, "test-org", "repo1"
            ).enrich(pull_requests)

        assert [c["sha"] for c in pull_requests[0]["__commits"]] == ["a1", "b2"]
        assert [c["sha"] for c in pull_requests[1]["__commits"]] == ["c3"]
        second_query = mock_request.await_args_list[1].kwargs["json_data"]["query"]
        assert 'after: "cursor-1"' in second_query
        assert "pr_8" not in second_query

    async def test_keeps_complete_pull_requests_when_follow_up_page_fails(
        self, graphql_client: GithubGraphQLClient
    ) -> None:
        responses: list[Any] = [
            _graphql_response(
                {
                    7: _graphql_pr_node(7, ["a1"], end_cursor="cursor-1"),
                    8: _graphql_pr_node(8, ["c3"]),
                }
            ),
            httpx.ConnectError("boom"),
        ]
        pull_requests: list[dict[str, Any]] = [{"number": 7}, {"number": 8}]

        with patch.object(
            graphql_client, "send_api_request", new=AsyncMock(side_effect=responses)
        ) as mock_request:
            await GraphQLPullRequestCommitsEnricher(
                graphql_client, "test-org", "repo1"
            ).enrich(pull_requests)

        assert "__commits" not in pull_requests[0]
        assert [c["sha"] for c in pull_requests[1]["__commits"]] == ["c3"]
        assert mock_request.await_count == 2

    async def test_reads_chunks_one_at_a_time(
        self, graphql_client: GithubGraphQLClient
    ) -> None:
        in_flight = 0
        max_in_flight = 0

        async def send(*args: Any, **kwargs: Any) -> dict[str, Any]:
            nonlocal in_flight, max_in_flight
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
            await asyncio.sleep(0)
            in_flight -= 1
            numbers = kwargs["query_params"]["pullRequests"]
            return _graphql_response(
                {n: _graphql_pr_node(n, [f"s{n}"]) for n in numbers}
            )

        pull_requests: list[dict[str, Any]] = [{"number": n} for n in range(1, 13)]

        with patch.object(
            graphql_client, "send_api_request", new=AsyncMock(side_effect=send)
        ) as mock_request:
            await GraphQLPullRequestCommitsEnricher(
                graphql_client, "test-org", "repo1"
            ).enrich(pull_requests)

        assert mock_request.await_count == 3
        assert max_in_flight == 1
        assert all(
            pr["__commits"][0]["sha"] == f"s{pr['number']}" for pr in pull_requests
        )

    async def test_keeps_reading_past_three_pages_when_pages_are_shrunk(
        self, graphql_client: GithubGraphQLClient
    ) -> None:
        # The transport shrank ``first``: four small pages still hold every commit.
        responses = [
            _graphql_response({7: _graphql_pr_node(7, ["a1"], end_cursor="c1")}),
            _graphql_response({7: _graphql_pr_node(7, ["b2"], end_cursor="c2")}),
            _graphql_response({7: _graphql_pr_node(7, ["c3"], end_cursor="c3")}),
            _graphql_response({7: _graphql_pr_node(7, ["d4"])}),
        ]
        pull_requests: list[dict[str, Any]] = [{"number": 7}]

        with patch.object(
            graphql_client, "send_api_request", new=AsyncMock(side_effect=responses)
        ):
            await GraphQLPullRequestCommitsEnricher(
                graphql_client, "test-org", "repo1"
            ).enrich(pull_requests)

        assert [c["sha"] for c in pull_requests[0]["__commits"]] == [
            "a1",
            "b2",
            "c3",
            "d4",
        ]

    async def test_single_heavy_pull_request_retries_with_smaller_pages(
        self, graphql_client: GithubGraphQLClient
    ) -> None:
        responses: list[Any] = [
            GraphQLErrorGroup([GraphQLClientError("too heavy")]),
            _graphql_response({7: _graphql_pr_node(7, ["a1"])}),
        ]
        pull_requests: list[dict[str, Any]] = [{"number": 7}]

        with patch.object(
            graphql_client, "send_api_request", new=AsyncMock(side_effect=responses)
        ) as mock_request:
            await GraphQLPullRequestCommitsEnricher(
                graphql_client, "test-org", "repo1"
            ).enrich(pull_requests)

        assert [c["sha"] for c in pull_requests[0]["__commits"]] == ["a1"]
        page_sizes = [
            call.kwargs["json_data"]["variables"]["first"]
            for call in mock_request.await_args_list
        ]
        assert page_sizes == [100, 50]

    async def test_single_pull_request_gives_up_after_smallest_page(
        self, graphql_client: GithubGraphQLClient
    ) -> None:
        pull_requests: list[dict[str, Any]] = [{"number": 7}]

        with patch.object(
            graphql_client,
            "send_api_request",
            new=AsyncMock(side_effect=GraphQLErrorGroup([GraphQLClientError("x")])),
        ) as mock_request:
            await GraphQLPullRequestCommitsEnricher(
                graphql_client, "test-org", "repo1"
            ).enrich(pull_requests)

        assert "__commits" not in pull_requests[0]
        page_sizes = [
            call.kwargs["json_data"]["variables"]["first"]
            for call in mock_request.await_args_list
        ]
        assert page_sizes == [100, 50, 25, 10]

    async def test_leaves_commits_unset_on_forbidden_field(
        self, graphql_client: GithubGraphQLClient
    ) -> None:
        pull_requests: list[dict[str, Any]] = [{"number": 7}]

        with patch.object(
            graphql_client,
            "send_api_request",
            new=AsyncMock(side_effect=GraphQLForbiddenFieldError({"email"})),
        ):
            await GraphQLPullRequestCommitsEnricher(
                graphql_client, "test-org", "repo1"
            ).enrich(pull_requests)

        assert "__commits" not in pull_requests[0]

    async def test_leaves_commits_unset_when_query_fails(
        self, graphql_client: GithubGraphQLClient
    ) -> None:
        pull_requests: list[dict[str, Any]] = [{"number": 7}]

        with patch.object(
            graphql_client,
            "send_api_request",
            new=AsyncMock(side_effect=httpx.ConnectError("boom")),
        ):
            await GraphQLPullRequestCommitsEnricher(
                graphql_client, "test-org", "repo1"
            ).enrich(pull_requests)

        assert "__commits" not in pull_requests[0]

    async def test_leaves_commits_unset_for_missing_pull_request(
        self, graphql_client: GithubGraphQLClient
    ) -> None:
        pull_requests: list[dict[str, Any]] = [{"number": 7}, {"number": 8}]

        with patch.object(
            graphql_client,
            "send_api_request",
            new=AsyncMock(
                return_value=_graphql_response({7: _graphql_pr_node(7, ["a1"])})
            ),
        ):
            await GraphQLPullRequestCommitsEnricher(
                graphql_client, "test-org", "repo1"
            ).enrich(pull_requests)

        assert [c["sha"] for c in pull_requests[0]["__commits"]] == ["a1"]
        assert "__commits" not in pull_requests[1]

    async def test_splits_pull_requests_when_query_is_too_heavy(
        self, graphql_client: GithubGraphQLClient
    ) -> None:
        responses = [
            GraphQLErrorGroup([GraphQLClientError("too heavy")]),
            _graphql_response({7: _graphql_pr_node(7, ["a1"])}),
            _graphql_response({8: _graphql_pr_node(8, ["c3"])}),
        ]
        pull_requests: list[dict[str, Any]] = [{"number": 7}, {"number": 8}]

        with patch.object(
            graphql_client, "send_api_request", new=AsyncMock(side_effect=responses)
        ):
            await GraphQLPullRequestCommitsEnricher(
                graphql_client, "test-org", "repo1"
            ).enrich(pull_requests)

        assert [c["sha"] for c in pull_requests[0]["__commits"]] == ["a1"]
        assert [c["sha"] for c in pull_requests[1]["__commits"]] == ["c3"]


@pytest.mark.asyncio
@pytest.mark.parametrize("include_commits", [True, False])
async def test_graphql_exporter_enriches_commits_only_when_requested(
    graphql_client: GithubGraphQLClient, include_commits: bool
) -> None:
    exporter = GraphQLPullRequestExporter(graphql_client)
    batch = [{"number": 7, "__repository": "repo1"}]

    def fetch_open(*args: Any, **kwargs: Any) -> Any:
        return _async_batches(batch)

    with (
        patch.object(exporter, "_fetch_open_pull_requests", side_effect=fetch_open),
        patch.object(
            GraphQLPullRequestCommitsEnricher, "enrich", new=AsyncMock()
        ) as mock_enrich,
    ):
        results = [
            page
            async for page in exporter.get_paginated_resources(
                ListPullRequestOptions(
                    organization="test-org",
                    repo_name="repo1",
                    repo={"name": "repo1"},
                    states=["open"],
                    max_results=None,
                    include_commits=include_commits,
                )
            )
        ]

    assert results == [batch]
    if include_commits:
        mock_enrich.assert_awaited_once_with(batch)
    else:
        mock_enrich.assert_not_awaited()
