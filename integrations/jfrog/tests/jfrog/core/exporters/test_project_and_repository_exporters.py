from typing import Any
from unittest.mock import MagicMock

from jfrog.core.exporters import ProjectExporter, RepositoryExporter
from jfrog.helpers.exceptions import JFrogPermissionError
from tests.helpers import collect, mock_client

PROJECTS = [{"project_key": "payments", "display_name": "Payments"}]


async def test_projects_without_members() -> None:
    client = mock_client({"access/api/v1/projects": PROJECTS})
    projects = await collect(
        ProjectExporter(client).get_paginated_resources({"include_members": False})
    )
    assert projects == PROJECTS
    assert client.send_api_request.await_count == 1


async def test_projects_with_members() -> None:
    client = mock_client(
        {
            "access/api/v1/projects": [dict(p) for p in PROJECTS],
            "access/api/v1/projects/payments/groups": {
                "members": [{"name": "leads", "roles": ["Project Admin"]}]
            },
            "access/api/v1/projects/payments/users": {
                "members": [{"name": "alice", "roles": ["Developer"]}]
            },
        }
    )
    [project] = await collect(
        ProjectExporter(client).get_paginated_resources({"include_members": True})
    )
    assert project["__members"] == [
        {"name": "leads", "roles": ["Project Admin"], "type": "group"},
        {"name": "alice", "roles": ["Developer"], "type": "user"},
    ]


async def test_projects_sync_without_member_access() -> None:
    def forbidden(**_: Any) -> None:
        raise JFrogPermissionError("no", status_code=403)

    client = mock_client(
        {
            "access/api/v1/projects": [dict(p) for p in PROJECTS],
            "access/api/v1/projects/payments/groups": forbidden,
            "access/api/v1/projects/payments/users": forbidden,
        }
    )
    [project] = await collect(
        ProjectExporter(client).get_paginated_resources({"include_members": True})
    )
    assert project["__members"] == []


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
    client = repository_client()
    repositories = await collect(RepositoryExporter(client).get_paginated_resources())
    by_key = {r["key"]: r for r in repositories}
    assert by_key["libs-local"]["__projectKey"] == "payments"
    assert by_key["libs-local"]["__storage"]["filesCount"] == 3
    assert by_key["hub-remote"]["__projectKey"] == "infra"
    assert by_key["hub-remote"]["__storage"]["filesCount"] == 7
    assert by_key["shared-local"]["__projectKey"] is None


async def test_repositories_sync_without_admin_endpoints() -> None:
    def forbidden(**_: object) -> None:
        raise JFrogPermissionError("no", status_code=403)

    client = repository_client(forbidden)
    repositories = await collect(RepositoryExporter(client).get_paginated_resources())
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
