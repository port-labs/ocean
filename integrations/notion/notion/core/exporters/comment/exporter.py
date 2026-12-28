from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from notion.clients.http.notion_client import NotionClient
from notion.clients.models import NotionObject
from notion.core.exporters.abstract_exporter import AbstractExporter
from notion.core.exporters.page import ListPageOptions, PageExporter

from .options import ListCommentOptions, SingleCommentOptions

COMMENTS_ENDPOINT = "comments"
COMMENT_ENDPOINT = "comments/{comment_id}"
CAPABILITY = "Read comments"
PAGE_KEY = "__page_id"


class CommentExporter(AbstractExporter[NotionClient]):
    """Open page discussions. Notion's API doesn't return resolved comments.

    Notion lists comments per block, so this makes one call per page (more
    for pages with over 100 comments). Narrow it with ``dataSourceIds``.
    Each comment gets ``__page_id``, the page it belongs to.

    Only page-level discussions are synced. Inline comments are parented by a
    block, and listing a page's comments isn't documented to include its
    blocks' comments, so syncing them from webhooks alone would let the next
    resync delete them again.
    """

    async def get_resource(self, options: SingleCommentOptions) -> RAW_ITEM:
        """The comment, or ``{}`` when it's gone or is an inline block comment.

        Its page comes from the re-fetched comment, never from the webhook.
        """
        comment = await self.client.send_api_request(
            COMMENT_ENDPOINT.format(comment_id=options.comment_id),
            capability=CAPABILITY,
        )
        page_id = NotionObject.of(comment).parent.page_id
        if not comment or not page_id:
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
                async for comments in self.client.send_paginated_request(
                    COMMENTS_ENDPOINT,
                    params={"block_id": page["id"]},
                    capability=CAPABILITY,
                ):
                    page_level = [
                        {**comment, PAGE_KEY: page["id"]}
                        for comment in comments
                        if NotionObject.of(comment).parent.type == "page_id"
                    ]
                    if page_level:
                        yield page_level
