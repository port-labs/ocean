from typing import Any

from jfrog.core.exporters import BuildExporter
from jfrog.core.exporters.build_exporter import group_builds, project_of_build_repo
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


def test_group_builds_uses_latest_run_and_its_last_promotion() -> None:
    runs = [
        run("ledger", "1", "2026-01-01T00:00:00.000Z"),
        run("ledger", "2", "2026-02-01T00:00:00.000Z"),
        # Same name in another project is another build.
        run("ledger", "9", "2026-01-15T00:00:00.000Z", repo="identity-build-info"),
    ]
    promotions = [
        promotion("ledger", "2", "staged", "2026-02-01T01:00:00.000Z"),
        promotion("ledger", "2", "released", "2026-02-02T00:00:00.000Z"),
        promotion("ledger", "1", "released", "2026-01-02T00:00:00.000Z"),
    ]
    builds = {b["buildRepo"]: b for b in group_builds(runs, promotions)}

    payments = builds["payments-build-info"]
    assert payments["runCount"] == 2
    assert payments["projectKey"] == "payments"
    assert payments["latest"]["number"] == "2"
    assert payments["latest"]["promotion"]["status"] == "released"
    assert builds["identity-build-info"]["latest"]["promotion"] is None


async def test_get_paginated_resources_reads_windows_and_vcs() -> None:
    queries: list[str] = []

    def aql(query: str) -> list[dict[str, Any]]:
        queries.append(query)
        if query.startswith("builds.find") and len(queries) == 1:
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
        BuildExporter(client).get_paginated_resources(
            {"lookback_days": 45, "include_vcs": True}
        )
    )
    # 45 days -> two 30-day windows, then one promotions query.
    assert [q.split("(")[0] for q in queries] == [
        "builds.find",
        "builds.find",
        "build.promotions.find",
    ]
    assert '"$and"' in queries[0]
    assert build["__vcs"] == [{"revision": "abc", "branch": "main"}]
    client.send_api_request.assert_awaited_with(
        "artifactory/api/build/ledger/1", params={"project": "payments"}
    )


async def test_get_single_resource_returns_none_without_runs() -> None:
    client = mock_client(aql=lambda query: [])
    build = await BuildExporter(client).get_single_resource(
        "ledger", "payments-build-info", {"lookback_days": 90}
    )
    assert build is None
