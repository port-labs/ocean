from typing import Any
from unittest.mock import MagicMock

from jfrog.core.exporters.repository import ListRepositoryOptions, RepositoryExporter
from jfrog.core.exporters.repository.exporter import repository_project
from jfrog.helpers.exceptions import JFrogPermissionError
from jfrog.helpers.utils import IgnoredError
from tests.helpers import collect, mock_client

REPOSITORIES = [
    {"key": "libs-local", "type": "LOCAL", "packageType": "Maven"},
    {"key": "hub-remote", "type": "REMOTE", "packageType": "Docker"},
    {"key": "shared-local", "type": "LOCAL", "packageType": "Generic"},
]
STORAGE = {
    "repositoriesSummaryList": [
        {"repoKey": "libs-local", "projectKey": "payments", "filesCount": 3},
        # A remote repository's files and project are under its cache.
        {"repoKey": "hub-remote-cache", "projectKey": "infra", "filesCount": 7},
        # Repositories outside any project are reported as "default".
        {"repoKey": "shared-local", "projectKey": "default", "filesCount": 1},
        {"repoKey": "TOTAL", "filesCount": 11},
    ]
}


def repository_client(storage: Any = STORAGE) -> MagicMock:
    return mock_client(
        {
            "artifactory/api/repositories": lambda **_: [dict(r) for r in REPOSITORIES],
            "artifactory/api/storageinfo": storage,
        }
    )


async def test_repositories_join_storage() -> None:
    repositories = await collect(
        RepositoryExporter(repository_client()).get_resources(ListRepositoryOptions())
    )
    by_key = {r["key"]: r for r in repositories}
    assert by_key["libs-local"]["__projectKey"] == "payments"
    assert by_key["libs-local"]["__storage"]["filesCount"] == 3
    assert by_key["hub-remote"]["__projectKey"] == "infra"
    assert by_key["hub-remote"]["__storage"]["filesCount"] == 7
    assert by_key["shared-local"]["__projectKey"] is None


async def test_repositories_sync_without_admin_endpoints() -> None:
    def forbidden(**_: object) -> None:
        raise JFrogPermissionError("GET", "artifactory/api/storageinfo")

    repositories = await collect(
        RepositoryExporter(repository_client(forbidden)).get_resources(
            ListRepositoryOptions()
        )
    )
    assert len(repositories) == 3
    assert repositories[0]["__storage"] == {}
    assert repositories[0]["__projectKey"] is None


async def test_repository_index_adds_remote_caches() -> None:
    index = await RepositoryExporter(repository_client()).get_repository_index()
    assert index["libs-local"] == {
        "type": "LOCAL",
        "packageType": "maven",
        "projectKey": "payments",
    }
    assert index["hub-remote-cache"] == {
        "type": "CACHE",
        "packageType": "docker",
        "projectKey": "infra",
    }


async def test_repository_project_ignores_a_missing_repository() -> None:
    client = mock_client({"artifactory/api/repositories/a": {"projectKey": "p"}})
    assert await repository_project(client, "a") == "p"
    assert await repository_project(client, "gone") is None
    ignored = client.send_api_request.await_args.kwargs["ignored_errors"]
    assert ignored == [IgnoredError(404, "Repository gone no longer exists")]
