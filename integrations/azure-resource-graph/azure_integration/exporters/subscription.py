from typing import Any
from collections.abc import AsyncGenerator
from port_ocean.utils.cache import cache_iterator_result
from azure_integration.exporters.base import BaseExporter
from azure_integration.options import SubscriptionExporterOptions
from azure_integration.clients.base import AzureRequest
from loguru import logger


class SubscriptionExporter(BaseExporter):
    @cache_iterator_result()
    async def get_paginated_resources(
        self, options: SubscriptionExporterOptions
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        request = AzureRequest(
            endpoint="subscriptions",
            data_key="value",
            api_version=options.api_version,
        )
        async for subscriptions in self.client.make_paginated_request(request):
            logger.info(f"Fetched batch of {len(subscriptions)} subscriptions")
            yield subscriptions
