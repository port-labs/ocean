from __future__ import annotations

from typing import Any

from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE
from port_ocean.utils.cache import cache_iterator_result

from azure_integration.foundry.core.exporters.endpoint_scoped_exporter import (
    EndpointScopedExporter,
)
from azure_integration.foundry.core.options import (
    ListResponsesOptions,
    SingleResponseOptions,
)
from azure_integration.foundry.foundry_incremental import RESPONSE_INCREMENTAL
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

    async def in_progress(self, options: ListResponsesOptions) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        async for page in self.iter_response_pages(options):
            rows.extend(
                item for item in page if Response.model_validate(item).is_in_progress()
            )
        return rows
