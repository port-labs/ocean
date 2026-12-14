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
from azure_integration.copilot_studio.helpers.utils import parse_component_data

# Dataverse `botcomponent` table: topics, knowledge, actions/tools, etc. of an agent.
BOT_COMPONENTS_PATH = "botcomponents"
MAX_CONCURRENT_ENVIRONMENTS = 10

# Everything except `content`. `data` holds the YAML definition (instructions, model,
# tool/trigger/knowledge settings); it is parsed into `__data` and the raw text dropped.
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
    "data",
)
SELECT_QUERY_PARAM = ",".join(SELECTED_FIELDS)


def enrich_component(
    component: dict[str, Any], environment: dict[str, Any]
) -> dict[str, Any]:
    """Replace the raw YAML `data` with its parsed form under `__data`."""
    raw = {key: value for key, value in component.items() if key != "data"}
    return {
        **raw,
        "__data": parse_component_data(component.get("data")),
        "__environment": environment,
    }


def build_query_params(component_types: list[int]) -> dict[str, str]:
    params = {"$select": SELECT_QUERY_PARAM}
    if component_types:
        params["$filter"] = " or ".join(
            f"componenttype eq {int(component_type)}"
            for component_type in component_types
        )
    return params


class AgentComponentExporter(AbstractExporter[DataverseClientFactory]):
    """Reads Copilot Studio agent components from each configured Dataverse environment.

    Each component gets `__environment` and `__data` (its parsed YAML definition, or
    None). `_parentbotid_value` is the owning agent's `botid`, which mappings use to
    relate it to its agent.
    """

    async def get_resource(self, options: SingleAgentComponentOptions) -> RAW_ITEM:
        component_id = str(uuid.UUID(options.component_id))
        environment = await EnvironmentExporter(self.client).get_resource(
            SingleEnvironmentOptions(environment_url=options.environment_url)
        )
        component = await self.client(options.environment_url).send_api_request(
            f"{BOT_COMPONENTS_PATH}({component_id})",
            params={"$select": SELECT_QUERY_PARAM},
        )
        return enrich_component(component, environment)

    async def _iter_environment_components(
        self, environment_url: str, component_types: list[int]
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        try:
            environment = await EnvironmentExporter(self.client).get_resource(
                SingleEnvironmentOptions(environment_url=environment_url)
            )
            async for page in self.client(environment_url).send_paginated_request(
                BOT_COMPONENTS_PATH, params=build_query_params(component_types)
            ):
                yield [enrich_component(component, environment) for component in page]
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
            for url in options.environment_urls
        ]
        async for page in stream_independent_async_iterators(
            *tasks, context="Copilot Studio agent components"
        ):
            if page:
                yield page
