from jfrog.core.exporters.artifact import (
    ArtifactExporter,
    ListArtifactOptions,
    SingleArtifactOptions,
)
from jfrog.core.exporters.artifact.exporter import artifact_repositories
from tests.helpers import collect, mock_client

INDEX = {
    "libs-local": {"type": "LOCAL", "packageType": "maven", "projectKey": None},
    "docker-local": {"type": "LOCAL", "packageType": "docker", "projectKey": None},
    "payments-build-info": {
        "type": "LOCAL",
        "packageType": "buildinfo",
        "projectKey": None,
    },
    "npm-remote-cache": {"type": "CACHE", "packageType": "npm", "projectKey": None},
    "npm-virtual": {"type": "VIRTUAL", "packageType": "npm", "projectKey": None},
}


def test_artifact_repositories_default_scope() -> None:
    assert artifact_repositories(INDEX) == ["libs-local"]
    assert artifact_repositories(INDEX, ["docker-local", "missing"]) == ["docker-local"]


async def test_artifacts_are_streamed_with_ids() -> None:
    queries: list[str] = []

    def aql(query: str) -> list[dict[str, str]]:
        queries.append(query)
        return [
            {"repo": "libs-local", "path": ".", "name": "a.tgz"},
            {"repo": "libs-local", "path": "com/acme", "name": "b.jar"},
        ]

    client = mock_client(
        {
            "artifactory/api/repositories": [
                {"key": "libs-local", "type": "LOCAL", "packageType": "Maven"}
            ]
        },
        aql=aql,
    )
    items = await collect(
        ArtifactExporter(client).get_resources(
            ListArtifactOptions(modified_since_days=30)
        )
    )
    assert [(item["repo"], item["path"], item["name"]) for item in items] == [
        ("libs-local", ".", "a.tgz"),
        ("libs-local", "com/acme", "b.jar"),
    ]
    assert '{"repo":"libs-local"}' in queries[0]
    assert '"path":{"$nmatch":".?*"}' in queries[0]
    assert '"modified":{"$gt":' in queries[0]


async def test_get_resource() -> None:
    client = mock_client(aql=lambda query: [{"repo": "r", "path": "p", "name": "n"}])
    item = await ArtifactExporter(client).get_resource(
        SingleArtifactOptions(repo="r", path="p", name="n")
    )
    assert item is not None and item["name"] == "n"
