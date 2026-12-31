from datetime import datetime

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
from notion.core.incremental import (
    edited_on_or_after,
    edited_since,
    edited_since_query,
)

from .options import ListPageOptions, SinglePageOptions

SEARCH_ENDPOINT = "search"
PAGE_ENDPOINT = "pages/{page_id}"
QUERY_DATA_SOURCE_ENDPOINT = "data_sources/{data_source_id}/query"
SEARCH_PAGES = SearchRequest(filter=SearchFilter(value="page"))
# Newest first is what lets an incremental listing stop early.
SEARCH_RECENT_PAGES = SearchRequest(
    filter=SearchFilter(value="page"), sort=LastEditedSort()
)
CAPABILITY = "Read content"


class PageExporter(AbstractExporter[NotionClient]):
    """Pages with their properties, including database rows and their status.

    With no data sources selected it lists every page shared with the
    integration through Search. With data sources selected it queries only
    those, which is exact and faster for big workspaces. Incremental resyncs
    list only pages edited since the cursor.
    """

    async def get_resource(self, options: SinglePageOptions) -> RAW_ITEM:
        return await self.client.send_api_request(
            PAGE_ENDPOINT.format(page_id=options.page_id), capability=CAPABILITY
        )

    async def get_resources(
        self, options: ListPageOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        if options.edited_since is None:
            pages_iterator = self._list_pages(options.data_source_ids)
        else:
            pages_iterator = self._list_pages_edited_since(
                options.data_source_ids, edited_since(options.edited_since)
            )
        async for pages in pages_iterator:
            yield pages

    @cache_iterator_result()
    async def _list_pages(
        self, data_source_ids: list[str]
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        """Cached for the resync: the comment kind walks the same pages."""
        if data_source_ids:
            for data_source_id in data_source_ids:
                async for results in self.client.send_paginated_request(
                    QUERY_DATA_SOURCE_ENDPOINT.format(data_source_id=data_source_id),
                    method="POST",
                    capability=CAPABILITY,
                ):
                    if pages := _live_pages(results):
                        yield pages
            return

        async for results in self.client.send_paginated_request(
            SEARCH_ENDPOINT, method="POST", json=SEARCH_PAGES, capability=CAPABILITY
        ):
            if pages := _live_pages(results):
                yield pages

    async def _list_pages_edited_since(
        self, data_source_ids: list[str], since: datetime
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        if data_source_ids:
            for data_source_id in data_source_ids:
                async for results in self.client.send_paginated_request(
                    QUERY_DATA_SOURCE_ENDPOINT.format(data_source_id=data_source_id),
                    method="POST",
                    json=edited_since_query(since),
                    capability=CAPABILITY,
                ):
                    if pages := _live_pages(results):
                        yield pages
            return

        async for results in self.client.send_paginated_request(
            SEARCH_ENDPOINT,
            method="POST",
            json=SEARCH_RECENT_PAGES,
            capability=CAPABILITY,
        ):
            recent = [item for item in results if edited_on_or_after(item, since)]
            if pages := _live_pages(recent):
                yield pages
            if len(recent) < len(results):
                return


def _live_pages(results: list[RAW_ITEM]) -> list[RAW_ITEM]:
    return [item for item in results if NotionObject.of(item).is_live("page")]
