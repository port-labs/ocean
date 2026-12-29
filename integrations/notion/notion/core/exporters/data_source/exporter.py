from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM
from port_ocean.utils.cache import cache_iterator_result

from notion.clients.http.notion_client import NotionClient
from notion.clients.models import (
    LastEditedSort,
    NotionObject,
    SearchFilter,
    SearchRequest,
)
from notion.core.exporters.abstract_exporter import AbstractExporter
from notion.core.incremental import edited_on_or_after, edited_since

from .options import ListDataSourceOptions, SingleDataSourceOptions

SEARCH_ENDPOINT = "search"
DATA_SOURCE_ENDPOINT = "data_sources/{data_source_id}"
SEARCH_DATA_SOURCES = SearchRequest(filter=SearchFilter(value="data_source"))
SEARCH_RECENT_DATA_SOURCES = SearchRequest(
    filter=SearchFilter(value="data_source"), sort=LastEditedSort()
)
CAPABILITY = "Read content"


class DataSourceExporter(AbstractExporter[NotionClient]):
    """The tables inside a database, with their property schema.

    Search returns data sources with their full ``properties`` schema, so no
    per-item call is needed. Incremental resyncs sort Search by
    ``last_edited_time`` and stop at the first data source older than the cursor.
    """

    async def get_resource(self, options: SingleDataSourceOptions) -> RAW_ITEM:
        return await self.client.send_api_request(
            DATA_SOURCE_ENDPOINT.format(data_source_id=options.data_source_id),
            capability=CAPABILITY,
        )

    async def get_resources(
        self, options: ListDataSourceOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        if options.edited_since is None:
            async for data_sources in self._list_data_sources():
                yield data_sources
            return

        since = edited_since(options.edited_since)
        async for results in self.client.send_paginated_request(
            SEARCH_ENDPOINT,
            method="POST",
            json=SEARCH_RECENT_DATA_SOURCES,
            capability=CAPABILITY,
        ):
            recent = [item for item in results if edited_on_or_after(item, since)]
            if data_sources := _live_data_sources(recent):
                yield data_sources
            if len(recent) < len(results):
                return

    @cache_iterator_result()
    async def _list_data_sources(self) -> ASYNC_GENERATOR_RESYNC_TYPE:
        """Cached for the resync: the database kind walks the same data sources."""
        async for results in self.client.send_paginated_request(
            SEARCH_ENDPOINT,
            method="POST",
            json=SEARCH_DATA_SOURCES,
            capability=CAPABILITY,
        ):
            if data_sources := _live_data_sources(results):
                yield data_sources


def _live_data_sources(results: list[RAW_ITEM]) -> list[RAW_ITEM]:
    return [item for item in results if NotionObject.of(item).is_live("data_source")]
