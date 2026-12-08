from typing import Any, Callable

from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from azure_integration.copilot_studio.clients.http.base_client import (
    CopilotStudioHttpClient,
)
from azure_integration.copilot_studio.core.exporters.abstract_exporter import (
    AbstractExporter,
)
from azure_integration.copilot_studio.core.options import (
    ListEnvironmentsOptions,
    SingleEnvironmentOptions,
)
from azure_integration.copilot_studio.helpers.constants import (
    ENVIRONMENTS_API_PATH,
    ENVIRONMENTS_API_VERSION,
    RETRIEVE_CURRENT_ORGANIZATION_PATH,
)
from azure_integration.copilot_studio.helpers.exceptions import CopilotStudioApiError


def _normalize_url(url: str | None) -> str | None:
    return url.strip().rstrip("/").lower() if url else None


def normalize_discovered_environment(raw: dict[str, Any]) -> dict[str, Any]:
    """Power Platform environment -> common shape; raw fields are kept."""
    return {
        **raw,
        "id": raw.get("id"),
        "displayName": raw.get("displayName"),
        "type": raw.get("type"),
        "region": raw.get("azureRegion") or raw.get("geo"),
        "url": _normalize_url(raw.get("dataverseOrganizationUrl")),
        "source": "discovery",
    }


def normalize_organization(
    environment_url: str, detail: dict[str, Any]
) -> dict[str, Any]:
    """RetrieveCurrentOrganization Detail -> common shape; raw fields are kept."""
    return {
        **detail,
        "id": detail.get("EnvironmentId") or detail.get("OrganizationId"),
        "displayName": detail.get("FriendlyName") or detail.get("UniqueName"),
        "type": None,
        "region": detail.get("Geo"),
        "url": _normalize_url(environment_url),
        "source": "configured",
    }


class EnvironmentExporter(AbstractExporter[CopilotStudioHttpClient]):
    """Lists environments from the Power Platform API, or reads configured Dataverse URLs.

    `client` is the Power Platform API client. Configured URLs are read through a
    per-environment Dataverse client from `dataverse_client_factory`.
    """

    def __init__(
        self,
        client: CopilotStudioHttpClient,
        dataverse_client_factory: Callable[[str], CopilotStudioHttpClient],
    ) -> None:
        super().__init__(client)
        self._dataverse_client_factory = dataverse_client_factory

    async def get_resource(self, options: SingleEnvironmentOptions) -> RAW_ITEM:
        url = options["environment_url"]
        dataverse = self._dataverse_client_factory(url)
        payload = await dataverse.send_api_request(RETRIEVE_CURRENT_ORGANIZATION_PATH)
        return normalize_organization(url, payload.get("Detail") or {})

    async def get_resources(
        self, options: ListEnvironmentsOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        if options["environment_urls"]:
            async for batch in self._get_configured(options["environment_urls"]):
                yield batch
            return
        async for batch in self._discover():
            yield batch

    async def _discover(self) -> ASYNC_GENERATOR_RESYNC_TYPE:
        async for page in self.client.send_paginated_request(
            ENVIRONMENTS_API_PATH, params={"api-version": ENVIRONMENTS_API_VERSION}
        ):
            # Only environments with Dataverse can host Copilot Studio agents.
            batch = [
                normalize_discovered_environment(env)
                for env in page
                if env.get("dataverseOrganizationUrl")
            ]
            logger.info(
                f"Discovered {len(batch)} Copilot Studio environments with Dataverse "
                f"(out of {len(page)} in page)"
            )
            if batch:
                yield batch

    async def _get_configured(self, urls: list[str]) -> ASYNC_GENERATOR_RESYNC_TYPE:
        batch: list[dict[str, Any]] = []
        for url in dict.fromkeys(urls):
            try:
                batch.append(
                    await self.get_resource(
                        SingleEnvironmentOptions(environment_url=url)
                    )
                )
            except CopilotStudioApiError as error:
                if not error.is_access_error:
                    raise
                logger.warning(
                    f"Skipping Copilot Studio environment {url}: not reachable with the "
                    f"integration identity ({error.status_code}). Add the app registration "
                    "as an application user in that environment."
                )
        if batch:
            yield batch
