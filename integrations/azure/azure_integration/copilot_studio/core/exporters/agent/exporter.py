import asyncio
import functools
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
from azure_integration.copilot_studio.core.exporters.agent.options import (
    ListAgentsOptions,
    SingleAgentOptions,
)
from azure_integration.copilot_studio.core.exporters.environment.exporter import (
    DataverseClientFactory,
    EnvironmentExporter,
)
from azure_integration.copilot_studio.core.exporters.environment.options import (
    SingleEnvironmentOptions,
)
from azure_integration.copilot_studio.helpers.exceptions import CopilotStudioApiError

# Dataverse `bot` table: one row per Copilot Studio agent.
BOTS_PATH = "bots"
MAX_CONCURRENT_ENVIRONMENTS = 10


class AgentExporter(AbstractExporter[DataverseClientFactory]):
    """Reads Copilot Studio agents from each configured Dataverse environment.

    Each agent gets `__environment` (`id`, `url`) so mappings can relate it to its
    `copilot-studio-environment`; the bot row itself does not carry the environment id.
    """

    async def _get_environment(self, environment_url: str) -> dict[str, Any]:
        environment = await EnvironmentExporter(self.client).get_resource(
            SingleEnvironmentOptions(environment_url=environment_url)
        )
        return {"id": environment["id"], "url": environment["url"]}

    async def get_resource(self, options: SingleAgentOptions) -> RAW_ITEM:
        environment = await self._get_environment(options.environment_url)
        agent = await self.client(options.environment_url).send_api_request(
            f"{BOTS_PATH}({options.agent_id})"
        )
        return {**agent, "__environment": environment}

    async def _iter_environment_agents(
        self, environment_url: str
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        try:
            environment = await self._get_environment(environment_url)
            async for page in self.client(environment_url).send_paginated_request(
                BOTS_PATH
            ):
                yield [{**agent, "__environment": environment} for agent in page]
        except CopilotStudioApiError as error:
            if not error.is_access_error:
                raise
            logger.warning(
                f"Skipping Copilot Studio agents in {environment_url}: not reachable "
                f"with the integration identity ({error.status_code}). Add the app "
                "registration as an application user in that environment."
            )

    async def get_resources(
        self, options: ListAgentsOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        semaphore = asyncio.Semaphore(MAX_CONCURRENT_ENVIRONMENTS)
        tasks = [
            semaphore_async_iterator(
                semaphore, functools.partial(self._iter_environment_agents, url)
            )
            for url in dict.fromkeys(options.environment_urls)
        ]
        async for page in stream_independent_async_iterators(
            *tasks, context="Copilot Studio agents"
        ):
            if page:
                yield page
