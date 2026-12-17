from typing import Any

from jfrog.core.exporters.docker_tag import (
    DockerTagExporter,
    ListDockerTagOptions,
    SingleDockerTagOptions,
)
from jfrog.core.exporters.docker_tag.exporter import docker_repositories
from jfrog.helpers.exceptions import JFrogPermissionError
from tests.helpers import collect, mock_client

INDEX: dict[str, dict[str, Any]] = {
    "payments-docker-local": {
        "type": "LOCAL",
        "packageType": "docker",
        "projectKey": "payments",
    },
    "hub-remote-cache": {"type": "CACHE", "packageType": "docker", "projectKey": None},
    "docker-virtual": {"type": "VIRTUAL", "packageType": "docker", "projectKey": None},
    "libs-local": {"type": "LOCAL", "packageType": "maven", "projectKey": None},
}
REPOSITORIES = [
    {"key": "payments-docker-local", "type": "LOCAL", "packageType": "Docker"},
    {"key": "identity-docker-local", "type": "LOCAL", "packageType": "Docker"},
]
STORAGE = {
    "repositoriesSummaryList": [
        {"repoKey": "payments-docker-local", "projectKey": "payments"}
    ]
}


def prop(
    path: str, key: str, value: str, repo: str = "payments-docker-local"
) -> dict[str, Any]:
    item = {
        "repo": repo,
        "path": path,
        "name": "manifest.json",
        "created": "c",
        "modified": "m",
        "size": 1,
    }
    return {"items": [item], "key": key, "value": value}


def rows_of(rows: list[dict[str, Any]], queries: list[str] | None = None) -> Any:
    """AQL double: answers each per-repository query with that repo's rows."""

    def aql(query: str) -> list[dict[str, Any]]:
        if queries is not None:
            queries.append(query)
        return [r for r in rows if f'"item.repo":"{r["items"][0]["repo"]}"' in query]

    return aql


def test_docker_repositories_filters_by_type_and_allow_list() -> None:
    assert list(docker_repositories(INDEX, include_remote_cache=False)) == [
        "payments-docker-local"
    ]
    assert set(docker_repositories(INDEX, include_remote_cache=True)) == {
        "payments-docker-local",
        "hub-remote-cache",
    }
    assert docker_repositories(INDEX, True, allowed=["hub-remote-cache"]).keys() == {
        "hub-remote-cache"
    }


async def test_tags_are_read_per_repository_and_join_xray() -> None:
    rows = [
        prop("ledger/1.0", "docker.repoName", "ledger"),
        prop("ledger/1.1", "docker.manifest", "1.1"),
        prop("ledger/1.0", "docker.manifest", "1.0"),
        prop("ledger/1.0", "build.name", "ledger-service"),
        prop("ledger/1.0", "docker.label.org.opencontainers.image.version", "1.0"),
        # Child manifest of a multi-arch image is not a tag.
        prop("ledger/sha256:abc", "docker.manifest", "sha256:abc"),
        prop("auth/2.0", "docker.manifest", "2.0", repo="identity-docker-local"),
    ]
    xray = {
        "data": [
            {
                "repo_full_path": "payments-docker-local/ledger/1.0/manifest.json",
                "sec_issues": {"critical": 2, "total": 5},
                "scans_status": {"overall": {"status": "DONE"}},
            }
        ],
        "offset": -1,
    }
    queries: list[str] = []
    client = mock_client(
        {
            "artifactory/api/repositories": REPOSITORIES,
            "artifactory/api/storageinfo": STORAGE,
            "xray/api/v1/artifacts": xray,
        },
        aql=rows_of(rows, queries),
    )
    batches = [
        batch
        async for batch in DockerTagExporter(client).get_resources(
            ListDockerTagOptions()
        )
    ]
    # One batch per repository; each AQL query is scoped to one repository.
    assert [len(batch) for batch in batches] == [2, 1]
    assert all('"item.repo":' in query for query in queries)
    by_tag = {(t["repo"], t["imageName"], t["tag"]): t for b in batches for t in b}
    assert set(by_tag) == {
        ("payments-docker-local", "ledger", "1.0"),
        ("payments-docker-local", "ledger", "1.1"),
        ("identity-docker-local", "auth", "2.0"),
    }
    tag = by_tag[("payments-docker-local", "ledger", "1.0")]
    assert tag["properties"]["build.name"] == "ledger-service"
    assert tag["projectKey"] == "payments"
    assert tag["labels"] == {"org.opencontainers.image.version": "1.0"}
    assert tag["__xray"]["sec_issues"]["critical"] == 2
    assert by_tag[("payments-docker-local", "ledger", "1.1")]["__xray"] is None


async def test_get_resource_reads_project_from_repository() -> None:
    client = mock_client(
        {
            "artifactory/api/repositories/payments-docker-local": {
                "projectKey": "payments"
            },
            "xray/api/v1/artifacts": {
                "data": [
                    {
                        "repo_full_path": "payments-docker-local/ledger/1.0/manifest.json",
                        "sec_issues": {"high": 1},
                    }
                ],
                "offset": -1,
            },
        },
        aql=lambda query: [prop("ledger/1.0", "build.name", "ledger-service")],
    )
    tag = await DockerTagExporter(client).get_resource(
        SingleDockerTagOptions(repo="payments-docker-local", path="ledger/1.0")
    )
    assert tag is not None
    assert (tag["repo"], tag["imageName"], tag["tag"]) == (
        "payments-docker-local",
        "ledger",
        "1.0",
    )
    assert tag["projectKey"] == "payments"
    assert tag["__xray"]["sec_issues"] == {"high": 1}
    [xray_call] = [
        c
        for c in client.send_api_request.await_args_list
        if c.args[0] == "xray/api/v1/artifacts"
    ]
    assert xray_call.kwargs["params"]["search"] == "ledger/1.0"


async def test_get_resource_returns_none_when_gone() -> None:
    client = mock_client(aql=lambda query: [])
    assert (
        await DockerTagExporter(client).get_resource(
            SingleDockerTagOptions(repo="r", path="a/1")
        )
        is None
    )


async def test_tags_sync_without_xray_access() -> None:
    def forbidden(**_: Any) -> None:
        raise JFrogPermissionError("GET", "xray/api/v1/artifacts")

    client = mock_client(
        {
            "artifactory/api/repositories": REPOSITORIES[:1],
            "artifactory/api/storageinfo": STORAGE,
            "xray/api/v1/artifacts": forbidden,
        },
        aql=rows_of([prop("ledger/1.0", "docker.manifest", "1.0")]),
    )
    [tag] = await collect(
        DockerTagExporter(client).get_resources(ListDockerTagOptions())
    )
    assert tag["__xray"] is None
