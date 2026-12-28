from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM
from port_ocean.utils.cache import cache_iterator_result

from notion.clients.http.notion_client import NotionClient
from notion.core.exporters.abstract_exporter import AbstractExporter

from .options import ListDataSourceOptions, SingleDataSourceOptions

SEARCH_ENDPOINT = "search"
DATA_SOURCE_ENDPOINT = "data_sources/{data_source_id}"
SEARCH_DATA_SOURCES = {"filter": {"property": "object", "value": "data_source"}}
CAPABILITY = "Read content"


class DataSourceExporter(AbstractExporter[NotionClient]):
    """The tables inside a database, with their property schema.

    Search returns data sources with their full ``properties`` schema, so no
    per-item call is needed.
    """

    async def get_resource(self, options: SingleDataSourceOptions) -> RAW_ITEM:
        return await self.client.send_api_request(
            DATA_SOURCE_ENDPOINT.format(data_source_id=options.data_source_id),
            capability=CAPABILITY,
        )

    async def get_resources(
        self, options: ListDataSourceOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        async for data_sources in self._list_data_sources():
            yield data_sources

    @cache_iterator_result()
    async def _list_data_sources(self) -> ASYNC_GENERATOR_RESYNC_TYPE:
        """Cached for the resync: the database kind walks the same data sources."""
        async for results in self.client.send_paginated_request(
            SEARCH_ENDPOINT,
            method="POST",
            json=SEARCH_DATA_SOURCES,
            capability=CAPABILITY,
        ):
            data_sources = [
                item
                for item in results
                if item.get("object") == "data_source" and not item.get("in_trash")
            ]
            if data_sources:
                yield data_sources
