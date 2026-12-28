from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from notion.clients.http.notion_client import NotionClient
from notion.core.exporters.abstract_exporter import AbstractExporter

from .options import ListPageOptions, SinglePageOptions

SEARCH_ENDPOINT = "search"
PAGE_ENDPOINT = "pages/{page_id}"
QUERY_DATA_SOURCE_ENDPOINT = "data_sources/{data_source_id}/query"
SEARCH_PAGES = {"filter": {"property": "object", "value": "page"}}
CAPABILITY = "Read content"


class PageExporter(AbstractExporter[NotionClient]):
    """Pages with their properties, including database rows and their status.

    With no data sources selected it lists every page shared with the
    integration through Search. With data sources selected it queries only
    those, which is exact and faster for big workspaces.
    """

    async def _get_resource(self, options: SinglePageOptions) -> RAW_ITEM:
        return await self.client.send_api_request(
            PAGE_ENDPOINT.format(page_id=options.page_id), capability=CAPABILITY
        )

    async def _get_resources(
        self, options: ListPageOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        if options.data_source_ids:
            for data_source_id in options.data_source_ids:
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


def _live_pages(results: list[RAW_ITEM]) -> list[RAW_ITEM]:
    return [
        item
        for item in results
        if item.get("object") == "page" and not item.get("in_trash")
    ]
