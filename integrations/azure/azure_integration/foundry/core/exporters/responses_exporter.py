from __future__ import annotations

from typing import Any

from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE
from port_ocean.utils.cache import cache_iterator_result

from azure_integration.foundry.clients.http.foundry_client import FoundryHttpClient
from azure_integration.foundry.core.exporters.endpoint_scoped_exporter import (
    EndpointScopedExporter,
)
from azure_integration.foundry.core.options import (
    ListResponsesOptions,
    SingleResponseOptions,
)
from azure_integration.foundry.foundry_incremental import RESPONSE_INCREMENTAL
from azure_integration.foundry.helpers.utils import agent_openai_protocol_path
from azure_integration.foundry.models.responses import Response


class ResponsesExporter(
    EndpointScopedExporter[ListResponsesOptions, SingleResponseOptions]
):
    """Responses via agent protocol and/or project openai/v1 list APIs."""

    resource = "responses"
    strategy = RESPONSE_INCREMENTAL

    @cache_iterator_result()
    async def iter_response_pages(
        self, options: ListResponsesOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        """Paginated response list, cached for the current Ocean event."""
        async for page in super().get_paginated_resources(options):
            yield page

    async def get_paginated_resources(
        self, options: ListResponsesOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        async for page in self.iter_response_pages(options):
            yield page

    async def get_latest(self, options: ListResponsesOptions) -> Response | None:
        path = (
            agent_openai_protocol_path(options.agent_id, self.resource)
            if options.agent_id
            else f"openai/v1/{self.resource}"
        )
        payload = await self.client.send_api_request(
            self.client.build_url(options.project_endpoint, path),
            params=options.model_dump(
                include={"conversation_id", "order", "limit"},
                exclude_none=True,
            ),
        )
        items = FoundryHttpClient.items_from_payload(payload)
        return Response.model_validate(items[0]) if items else None

    async def in_progress(self, options: ListResponsesOptions) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        async for page in self.iter_response_pages(options):
            rows.extend(
                item for item in page if Response.model_validate(item).is_in_progress()
            )
        return rows
