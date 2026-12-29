from collections.abc import AsyncIterator
from typing import Any

from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from notion.clients.http.notion_client import NotionClient
from notion.clients.models import NotionObject
from notion.core.exporters.abstract_exporter import AbstractExporter
from notion.core.exporters.page import ListPageOptions, PageExporter

from .options import ListCommentOptions, SingleCommentOptions

COMMENTS_ENDPOINT = "comments"
COMMENT_ENDPOINT = "comments/{comment_id}"
BLOCK_ENDPOINT = "blocks/{block_id}"
BLOCK_CHILDREN_ENDPOINT = "blocks/{block_id}/children"
CAPABILITY = "Read comments"
CONTENT_CAPABILITY = "Read content"
PAGE_KEY = "__page_id"
# Child pages and databases are pages of their own, synced on their own.
NOT_PAGE_CONTENT = {"child_page", "child_database"}
# Blocks nest far less than this; it only stops a parent loop.
MAX_BLOCK_DEPTH = 64


class CommentExporter(AbstractExporter[NotionClient]):
    """Open comments. Notion's API doesn't return resolved comments.

    Notion lists comments per block, and a page's listing holds only its
    page-level discussion. So this makes one call per page, and with
    ``include_inline`` also walks every block of the page and lists each
    one's comments: one call per block. Narrow it with ``dataSourceIds``.
    Each comment gets ``__page_id``, the page it belongs to.
    """

    async def get_resource(self, options: SingleCommentOptions) -> RAW_ITEM:
        """The comment, or ``{}`` when it's gone or an inline one isn't wanted.

        Its page comes from Notion, never from the webhook.
        """
        comment = await self.client.send_api_request(
            COMMENT_ENDPOINT.format(comment_id=options.comment_id),
            capability=CAPABILITY,
        )
        if not comment:
            return {}
        parent = NotionObject.of(comment).parent
        page_id = parent.page_id
        if not page_id and options.include_inline and parent.block_id:
            page_id = await self._page_of_block(parent.block_id)
        if not page_id:
            return {}
        return {**comment, PAGE_KEY: page_id}

    async def get_resources(
        self, options: ListCommentOptions
    ) -> ASYNC_GENERATOR_RESYNC_TYPE:
        pages = PageExporter(self.client).get_resources(
            ListPageOptions(data_source_ids=options.data_source_ids)
        )
        async for batch in pages:
            for page in batch:
                async for comments in self._comments_on(page["id"], page["id"]):
                    # Today a page's listing holds only these; keep it so.
                    page_level = [
                        comment
                        for comment in comments
                        if NotionObject.of(comment).parent.type == "page_id"
                    ]
                    if page_level:
                        yield page_level
                if options.include_inline:
                    async for block_id in self._blocks_of(page["id"]):
                        async for comments in self._comments_on(block_id, page["id"]):
                            yield comments

    async def _comments_on(
        self, block_id: str, page_id: str
    ) -> AsyncIterator[list[dict[str, Any]]]:
        async for comments in self.client.send_paginated_request(
            COMMENTS_ENDPOINT,
            params={"block_id": block_id},
            capability=CAPABILITY,
            # A page or block deleted mid-resync has no comments left to list.
            missing_ok=True,
        ):
            if comments:
                yield [{**comment, PAGE_KEY: page_id} for comment in comments]

    async def _blocks_of(self, page_id: str) -> AsyncIterator[str]:
        """Every block of the page, nested ones included, depth first."""
        pending = [page_id]
        while pending:
            parent_id = pending.pop()
            async for blocks in self.client.send_paginated_request(
                BLOCK_CHILDREN_ENDPOINT.format(block_id=parent_id),
                capability=CONTENT_CAPABILITY,
                missing_ok=True,
            ):
                for block in blocks:
                    if block.get("type") in NOT_PAGE_CONTENT:
                        continue
                    yield block["id"]
                    if block.get("has_children"):
                        pending.append(block["id"])

    async def _page_of_block(self, block_id: str) -> str | None:
        """Follow the block's parents up to its page."""
        for _ in range(MAX_BLOCK_DEPTH):
            block = await self.client.send_api_request(
                BLOCK_ENDPOINT.format(block_id=block_id),
                capability=CONTENT_CAPABILITY,
            )
            parent = NotionObject.of(block).parent
            if parent.page_id:
                return parent.page_id
            if not parent.block_id:
                return None
            block_id = parent.block_id
        return None
