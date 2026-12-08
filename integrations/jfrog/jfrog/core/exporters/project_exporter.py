import asyncio
from typing import Any

from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from jfrog.core.exporters.abstract_exporter import AbstractJFrogExporter
from jfrog.clients.client import JFrogClient
from jfrog.core.options import ProjectOptions

PROJECTS_ENDPOINT = "access/api/v1/projects"


class ProjectExporter(AbstractJFrogExporter[JFrogClient]):
    async def list_projects(self) -> list[dict[str, Any]]:
        # Not paginated: one response holds every project the token can see.
        return await self.client.send_api_request(PROJECTS_ENDPOINT) or []

    async def _members(self, project_key: str) -> list[dict[str, Any]]:
        """Users and groups of a project with their roles. JFrog has no bulk
        endpoint for this, so it costs two calls per project."""
        groups, users = await asyncio.gather(
            self.client.send_api_request(f"{PROJECTS_ENDPOINT}/{project_key}/groups"),
            self.client.send_api_request(f"{PROJECTS_ENDPOINT}/{project_key}/users"),
        )
        return [
            {**member, "type": member_type}
            for member_type, response in (("group", groups), ("user", users))
            for member in (response or {}).get("members", [])
        ]

    async def get_paginated_resources(
        self, options: ProjectOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        projects = await self.list_projects()
        if options.get("include_members") and projects:
            members = await asyncio.gather(
                *(self._members(project["project_key"]) for project in projects)
            )
            for project, project_members in zip(projects, members):
                project["__members"] = project_members
        if projects:
            yield projects
