from jfrog.core.exporters.project import (
    ListProjectOptions,
    ProjectExporter,
    SingleProjectOptions,
)
from tests.helpers import collect, mock_client

PROJECTS = [{"project_key": "payments", "display_name": "Payments"}]


async def test_projects_without_enrichments() -> None:
    client = mock_client({"access/api/v1/projects": PROJECTS})
    projects = await collect(
        ProjectExporter(client).get_resources(ListProjectOptions())
    )
    assert projects == PROJECTS
    assert client.send_api_request.await_count == 1


async def test_projects_with_members_enrichment() -> None:
    client = mock_client(
        {
            "access/api/v1/projects": [dict(p) for p in PROJECTS],
            "access/api/v1/projects/payments/groups": {
                "members": [{"name": "leads", "roles": ["Project Admin"]}]
            },
            "access/api/v1/projects/payments/users": {"members": []},
        }
    )
    [project] = await collect(
        ProjectExporter(client).get_resources(
            ListProjectOptions(enrichments=["members"])
        )
    )
    assert project["__members"] == [
        {"name": "leads", "roles": ["Project Admin"], "type": "group"}
    ]


async def test_get_resource() -> None:
    client = mock_client({"access/api/v1/projects/payments": dict(PROJECTS[0])})
    project = await ProjectExporter(client).get_resource(
        SingleProjectOptions(project_key="payments")
    )
    assert project == PROJECTS[0]
