from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from jfrog.clients.http.jfrog_client import JFrogClient
from jfrog.core.exporters.abstract_exporter import AbstractExporter
from jfrog.core.exporters.project.enrichers import MembersEnricher
from jfrog.core.exporters.project.options import (
    ListProjectOptions,
    SingleProjectOptions,
)
from jfrog.helpers.utils import IgnoredError

PROJECTS_ENDPOINT = "access/api/v1/projects"
PROJECT_ENDPOINT = "access/api/v1/projects/{project_key}"


class ProjectExporter(AbstractExporter[JFrogClient]):
    enrichers = {"members": MembersEnricher}

    async def _get_resource(self, options: SingleProjectOptions) -> RAW_ITEM | None:
        return await self.client.send_api_request(
            PROJECT_ENDPOINT.format(project_key=options.project_key),
            ignored_errors=[
                IgnoredError(404, f"Project {options.project_key} no longer exists")
            ],
        )

    async def _get_resources(
        self, options: ListProjectOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        # Not paginated: one response holds every project the token can see.
        projects = await self.client.send_api_request(PROJECTS_ENDPOINT) or []
        if projects:
            yield projects
