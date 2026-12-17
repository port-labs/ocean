from typing import Any

from jfrog.core.exporters.build import (
    BuildExporter,
    ListBuildOptions,
    SingleBuildOptions,
)
from jfrog.core.exporters.build.exporter import (
    latest_promotions,
    project_of_build_repo,
    to_build,
)
from tests.helpers import collect, mock_client


def run(
    name: str, number: str, started: str, repo: str = "payments-build-info"
) -> dict[str, Any]:
    return {
        "build.name": name,
        "build.number": number,
        "build.started": started,
        "build.repo": repo,
        "build.url": f"https://ci/{name}/{number}",
        "build.created_by": "ci",
    }


def promotion(name: str, number: str, status: str, created: str) -> dict[str, Any]:
    return {
        "build.promotion.status": status,
        "build.promotion.created": created,
        "builds": [
            {
                "build.name": name,
                "build.number": number,
                "build.repo": "payments-build-info",
            }
        ],
    }


def test_project_of_build_repo() -> None:
    assert project_of_build_repo("payments-build-info") == "payments"
    assert project_of_build_repo("artifactory-build-info") is None


def test_to_build_uses_latest_run_and_its_last_promotion() -> None:
    runs = [
        run("ledger", "1", "2026-01-01T00:00:00.000Z"),
        run("ledger", "2", "2026-02-01T00:00:00.000Z"),
    ]
    promotions = latest_promotions(
        [
            promotion("ledger", "2", "staged", "2026-02-01T01:00:00.000Z"),
            promotion("ledger", "2", "released", "2026-02-02T00:00:00.000Z"),
            promotion("ledger", "1", "released", "2026-01-02T00:00:00.000Z"),
        ]
    )
    build = to_build(runs, promotions)
    assert build["runCount"] == 2
    assert build["projectKey"] == "payments"
    assert build["latest"]["number"] == "2"
    assert build["latest"]["promotion"]["status"] == "released"


async def test_runs_are_grouped_per_repo_and_name() -> None:
    # AQL returns runs sorted by repo, name, number, started.
    runs = [
        run("ledger", "9", "2026-01-15T00:00:00.000Z", repo="identity-build-info"),
        run("ledger", "1", "2026-01-01T00:00:00.000Z"),
        run("ledger", "2", "2026-02-01T00:00:00.000Z"),
    ]
    client = mock_client(
        aql=lambda query: runs if query.startswith("builds.find") else []
    )
    builds = await collect(
        BuildExporter(client).get_resources(ListBuildOptions(lookback_days=90))
    )
    assert [(b["buildRepo"], b["runCount"]) for b in builds] == [
        ("identity-build-info", 1),
        ("payments-build-info", 2),
    ]
    assert builds[0]["latest"]["promotion"] is None


async def test_builds_beyond_one_aql_page_are_all_read() -> None:
    # 1,500 runs of 3 builds: more than one 1,000-row AQL page.
    runs = [
        run(f"svc-{i // 500}", str(i), f"2026-01-01T00:00:{i % 60:02d}.000Z")
        for i in range(1500)
    ]
    client = mock_client(
        aql=lambda query: runs if query.startswith("builds.find") else []
    )
    builds = await collect(
        BuildExporter(client).get_resources(ListBuildOptions(lookback_days=90))
    )
    assert sorted((b["name"], b["runCount"]) for b in builds) == [
        ("svc-0", 500),
        ("svc-1", 500),
        ("svc-2", 500),
    ]


async def test_vcs_enrichment_reads_build_info() -> None:
    queries: list[str] = []

    def aql(query: str) -> list[dict[str, Any]]:
        queries.append(query)
        if query.startswith("builds.find"):
            return [run("ledger", "1", "2026-01-01T00:00:00.000Z")]
        return []

    client = mock_client(
        {
            "artifactory/api/build/ledger/1": {
                "buildInfo": {"vcs": [{"revision": "abc", "branch": "main"}]}
            }
        },
        aql=aql,
    )
    [build] = await collect(
        BuildExporter(client).get_resources(
            ListBuildOptions(lookback_days=45, enrichments=["vcs"])
        )
    )
    # Promotions first, then the runs; both sorted for stable paging.
    assert [q.split("(")[0] for q in queries] == [
        "build.promotions.find",
        "builds.find",
    ]
    assert all(".sort(" in query for query in queries)
    assert build["__vcs"] == [{"revision": "abc", "branch": "main"}]
    assert client.send_api_request.await_args.args == (
        "artifactory/api/build/ledger/1",
    )
    assert client.send_api_request.await_args.kwargs["params"] == {
        "project": "payments"
    }


async def test_builds_without_enrichments_have_no_vcs() -> None:
    client = mock_client(
        aql=lambda query: (
            [run("ledger", "1", "2026-01-01T00:00:00.000Z")]
            if query.startswith("builds.find")
            else []
        )
    )
    [build] = await collect(BuildExporter(client).get_resources(ListBuildOptions()))
    assert "__vcs" not in build
    client.send_api_request.assert_not_awaited()


async def test_get_resource_returns_none_without_runs() -> None:
    client = mock_client(aql=lambda query: [])
    build = await BuildExporter(client).get_resource(
        SingleBuildOptions(name="ledger", build_repo="payments-build-info")
    )
    assert build is None


async def test_get_resource_filters_by_name_and_repo() -> None:
    queries: list[str] = []

    def aql(query: str) -> list[dict[str, Any]]:
        queries.append(query)
        if query.startswith("builds.find"):
            return [run("ledger", "3", "2026-01-01T00:00:00.000Z")]
        return []

    build = await BuildExporter(mock_client(aql=aql)).get_resource(
        SingleBuildOptions(name="ledger", build_repo="payments-build-info")
    )
    assert build is not None and build["latest"]["number"] == "3"
    assert all('"name":"ledger"' in q or '"build.name":"ledger"' in q for q in queries)
