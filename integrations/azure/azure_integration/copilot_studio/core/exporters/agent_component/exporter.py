import asyncio
import functools
import uuid
from typing import Any

from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM
from port_ocean.utils.async_iterators import (
    semaphore_async_iterator,
    stream_independent_async_iterators,
)

from azure_integration.copilot_studio.core.exporters.abstract_exporter import (
    AbstractExporter,
)
from azure_integration.copilot_studio.core.exporters.agent_component.options import (
    ListAgentComponentsOptions,
    SingleAgentComponentOptions,
)
from azure_integration.copilot_studio.core.exporters.environment.exporter import (
    DataverseClientFactory,
    EnvironmentExporter,
)
from azure_integration.copilot_studio.core.exporters.environment.options import (
    SingleEnvironmentOptions,
)
from azure_integration.copilot_studio.helpers.exceptions import CopilotStudioApiError

# Dataverse `botcomponent` table: topics, knowledge, actions/tools, etc. of an agent.
BOT_COMPONENTS_PATH = "botcomponents"
MAX_CONCURRENT_ENVIRONMENTS = 10

# Everything except `content` and `data`, which hold the full (large) component
# definition and are not needed to catalog the component.
SELECTED_FIELDS = (
    "botcomponentid",
    "name",
    "schemaname",
    "description",
    "componenttype",
    "category",
    "language",
    "statecode",
    "statuscode",
    "_parentbotid_value",
    "_ownerid_value",
    "_createdby_value",
    "createdon",
    "modifiedon",
)


def build_query_params(component_types: list[int]) -> dict[str, str]:
    params = {"$select": ",".join(SELECTED_FIELDS)}
    if component_types:
        params["$filter"] = " or ".join(
            f"componenttype eq {int(component_type)}"
            for component_type in dict.fromkeys(component_types)
        )
    return params


class AgentComponentExporter(AbstractExporter[DataverseClientFactory]):
    """Reads Copilot Studio agent components from each configured Dataverse environment.

    Each component gets `__environment` (`id`, `url`); `_parentbotid_value` is the
    owning agent's `botid`, which mappings use to relate it to its agent.
    """

    async def _get_environment(self, environment_url: str) -> dict[str, Any]:
        environment = await EnvironmentExporter(self.client).get_resource(
            SingleEnvironmentOptions(environment_url=environment_url)
        )
        return {"id": environment["id"], "url": environment["url"]}

    async def get_resource(self, options: SingleAgentComponentOptions) -> RAW_ITEM:
        component_id = str(uuid.UUID(options.component_id))
        environment = await self._get_environment(options.environment_url)
        component = await self.client(options.environment_url).send_api_request(
            f"{BOT_COMPONENTS_PATH}({component_id})",
            params={"$select": ",".join(SELECTED_FIELDS)},
        )
        return {**component, "__environment": environment}

    async def _iter_environment_components(
        self, environment_url: str, component_types: list[int]
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        try:
            environment = await self._get_environment(environment_url)
            async for page in self.client(environment_url).send_paginated_request(
                BOT_COMPONENTS_PATH, params=build_query_params(component_types)
            ):
                yield [
                    {**component, "__environment": environment} for component in page
                ]
        except CopilotStudioApiError as error:
            if not error.is_access_error:
                raise
            logger.warning(
                f"Skipping Copilot Studio agent components in {environment_url}: not "
                f"reachable with the integration identity ({error.status_code}). Add "
                "the app registration as an application user in that environment."
            )

    async def get_resources(
        self, options: ListAgentComponentsOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        semaphore = asyncio.Semaphore(MAX_CONCURRENT_ENVIRONMENTS)
        tasks = [
            semaphore_async_iterator(
                semaphore,
                functools.partial(
                    self._iter_environment_components, url, options.component_types
                ),
            )
            for url in dict.fromkeys(options.environment_urls)
        ]
        async for page in stream_independent_async_iterators(
            *tasks, context="Copilot Studio agent components"
        ):
            if page:
                yield page
