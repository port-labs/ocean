from unittest.mock import AsyncMock, MagicMock, patch

from port_ocean.core.handlers.webhook.webhook_event import WebhookEvent

from notion.config.selectors import NotionCommentSelector
from notion.webhook.webhook_processors import comment_webhook_processor
from notion.webhook.webhook_processors.comment_webhook_processor import (
    CommentWebhookProcessor,
)
from tests.payloads import CHILD_PAGE_ID, COMMENT_ID, comment, event, page

PAYLOAD = event(
    "comment.created",
    COMMENT_ID,
    "comment",
    page_id=CHILD_PAGE_ID,
    parent={"id": CHILD_PAGE_ID, "type": "page"},
)


def _processor(payload: dict) -> CommentWebhookProcessor:  # type: ignore[type-arg]
    return CommentWebhookProcessor(
        WebhookEvent(trace_id="t", payload=payload, headers={})
    )


async def _handle(payload: dict, fetched: dict) -> tuple[list, list]:  # type: ignore[type-arg]
    client = MagicMock()
    client.send_api_request = AsyncMock(return_value=fetched)
    with patch.object(
        comment_webhook_processor, "create_notion_client", return_value=client
    ):
        result = await _processor(payload).handle_event(payload, MagicMock())
    assert client.send_api_request.await_args.args == (f"comments/{COMMENT_ID}",)
    return result.updated_raw_results, result.deleted_raw_results


async def test_new_comment_is_upserted_with_its_page() -> None:
    processor = _processor(PAYLOAD)
    assert processor._handles(PAYLOAD)
    assert await processor.get_matching_kinds(processor.event) == ["comment"]
    updated, deleted = await _handle(PAYLOAD, comment())
    assert updated == [{**comment(), "__page_id": CHILD_PAGE_ID}] and deleted == []


async def test_deleted_comment_is_removed() -> None:
    payload = {**PAYLOAD, "type": "comment.deleted"}
    assert await _handle(payload, {}) == ([], [{"id": COMMENT_ID}])


def _selector(*ids: str) -> NotionCommentSelector:
    return NotionCommentSelector.parse_obj(
        {"query": "true", "dataSourceIds": list(ids)}
    )


async def test_narrowed_resource_skips_comments_on_other_data_sources() -> None:
    responses = {
        f"comments/{COMMENT_ID}": comment(),
        f"pages/{CHILD_PAGE_ID}": page(),  # its data source is DATA_SOURCE_ID
    }
    client = MagicMock()
    client.send_api_request = AsyncMock(
        side_effect=lambda endpoint, **_: responses[endpoint]
    )
    config = MagicMock()
    with patch.object(
        comment_webhook_processor, "create_notion_client", return_value=client
    ):
        config.selector = _selector("another-ds")
        skipped = await _processor(PAYLOAD).handle_event(PAYLOAD, config)
        config.selector = _selector(page()["parent"]["data_source_id"])
        kept = await _processor(PAYLOAD).handle_event(PAYLOAD, config)
    # Removed in case the page moved out of the selected data sources.
    assert skipped.updated_raw_results == []
    assert skipped.deleted_raw_results == [{"id": COMMENT_ID}]
    assert kept.updated_raw_results == [{**comment(), "__page_id": CHILD_PAGE_ID}]


async def test_inline_comment_syncs_only_when_the_selector_opts_in() -> None:
    inline = {
        **comment(),
        "parent": {"type": "block_id", "block_id": "a-paragraph-block"},
    }
    responses = {
        f"comments/{COMMENT_ID}": inline,
        "blocks/a-paragraph-block": {
            "object": "block",
            "id": "a-paragraph-block",
            "type": "paragraph",
            "has_children": False,
            "parent": {"type": "page_id", "page_id": CHILD_PAGE_ID},
        },
    }
    client = MagicMock()
    client.send_api_request = AsyncMock(
        side_effect=lambda endpoint, **_: responses[endpoint]
    )
    config = MagicMock()
    with patch.object(
        comment_webhook_processor, "create_notion_client", return_value=client
    ):
        config.selector = NotionCommentSelector.parse_obj({"query": "true"})
        off = await _processor(PAYLOAD).handle_event(PAYLOAD, config)
        config.selector = NotionCommentSelector.parse_obj(
            {"query": "true", "includeInlineComments": True}
        )
        on = await _processor(PAYLOAD).handle_event(PAYLOAD, config)
    # Off, the resync wouldn't list it either, so it's removed, not added.
    assert off.updated_raw_results == [] and off.deleted_raw_results == [
        {"id": COMMENT_ID}
    ]
    assert on.updated_raw_results == [{**inline, "__page_id": CHILD_PAGE_ID}]
