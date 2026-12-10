import asyncio
from collections.abc import Callable

from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from azure_integration.copilot_studio.clients.http.base_client import (
    CopilotStudioHttpClient,
)
from azure_integration.copilot_studio.core.exporters.abstract_exporter import (
    AbstractExporter,
)
from azure_integration.copilot_studio.core.exporters.environment.models import (
    RetrieveCurrentOrganizationResponse,
)
from azure_integration.copilot_studio.core.exporters.environment.options import (
    ListEnvironmentsOptions,
    SingleEnvironmentOptions,
)
from azure_integration.copilot_studio.helpers.exceptions import CopilotStudioApiError

RETRIEVE_CURRENT_ORGANIZATION_PATH = (
    "RetrieveCurrentOrganization(AccessType=@p1)"
    "?@p1=Microsoft.Dynamics.CRM.EndpointAccessType'Default'"
)

MAX_CONCURRENT_ENVIRONMENTS = 10

DataverseClientFactory = Callable[[str], CopilotStudioHttpClient]


class EnvironmentExporter(AbstractExporter[DataverseClientFactory]):
    """Reads the configured Dataverse environments.

    `client` builds a Dataverse client per environment URL, since each environment
    needs its own token scope.
    """

    async def get_resource(self, options: SingleEnvironmentOptions) -> RAW_ITEM:
        url = options.environment_url
        dataverse = self.client(url)
        payload = await dataverse.send_api_request(RETRIEVE_CURRENT_ORGANIZATION_PATH)
        organization = RetrieveCurrentOrganizationResponse.model_validate(payload)
        return organization.Detail.to_environment(url)

    async def _get_resource_or_skip(
        self, url: str, semaphore: asyncio.Semaphore
    ) -> RAW_ITEM | None:
        async with semaphore:
            try:
                return await self.get_resource(
                    SingleEnvironmentOptions(environment_url=url)
                )
            except CopilotStudioApiError as error:
                if not error.is_access_error:
                    raise
                logger.warning(
                    f"Skipping Copilot Studio environment {url}: not reachable with the "
                    f"integration identity ({error.status_code}). Add the app registration "
                    "as an application user in that environment."
                )
                return None

    async def get_resources(
        self, options: ListEnvironmentsOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        semaphore = asyncio.Semaphore(MAX_CONCURRENT_ENVIRONMENTS)
        results = await asyncio.gather(
            *(
                self._get_resource_or_skip(url, semaphore)
                for url in dict.fromkeys(options.environment_urls)
            )
        )
        if batch := [item for item in results if item is not None]:
            yield batch
