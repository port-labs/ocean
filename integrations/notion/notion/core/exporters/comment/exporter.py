from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from notion.clients.http.notion_client import NotionClient
from notion.core.exporters.abstract_exporter import AbstractExporter
from notion.core.exporters.page import ListPageOptions, PageExporter

from .options import ListCommentOptions, SingleCommentOptions

COMMENTS_ENDPOINT = "comments"
COMMENT_ENDPOINT = "comments/{comment_id}"
CAPABILITY = "Read comments"
PAGE_KEY = "__page_id"


class CommentExporter(AbstractExporter[NotionClient]):
    """Open comments on pages. Notion's API doesn't return resolved comments.

    Notion lists comments per block, so this makes one call per page (more
    for pages with over 100 comments). Narrow it with ``dataSourceIds``.
    Each comment gets ``__page_id``, the page it belongs to.
    """

    async def _get_resource(self, options: SingleCommentOptions) -> RAW_ITEM:
        comment = await self.client.send_api_request(
            COMMENT_ENDPOINT.format(comment_id=options.comment_id),
            capability=CAPABILITY,
        )
        if comment:
            comment[PAGE_KEY] = options.page_id or _page_id(comment)
        return comment

    async def _get_resources(
        self, options: ListCommentOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        pages = PageExporter(self.client).get_resources(
            ListPageOptions(data_source_ids=options.data_source_ids)
        )
        async for batch in pages:
            for page in batch:
                async for comments in self.client.send_paginated_request(
                    COMMENTS_ENDPOINT,
                    params={"block_id": page["id"]},
                    capability=CAPABILITY,
                ):
                    yield [{**comment, PAGE_KEY: page["id"]} for comment in comments]


def _page_id(comment: RAW_ITEM) -> str | None:
    parent = comment.get("parent") or {}
    return parent.get("page_id")
