from unittest.mock import MagicMock

import pytest
from port_ocean.core.handlers.webhook.webhook_event import WebhookEvent

from notion.webhook.registry import PROCESSORS
from notion.webhook.webhook_processors.ignored_events_webhook_processor import (
    IgnoredEventsWebhookProcessor,
)
from tests.notion.webhook.webhook_processors.test_abstract_webhook_processor import (
    signed_event,
)
from tests.payloads import CHILD_PAGE_ID, event

# Every event type Notion's subscription form offers (December 2026).
NOTION_EVENTS = [
    "page.content_updated",
    "page.created",
    "page.deleted",
    "page.locked",
    "page.moved",
    "page.permissions_updated",
    "page.properties_updated",
    "page.undeleted",
    "page.unlocked",
    "database.content_updated",
    "database.created",
    "database.deleted",
    "database.moved",
    "database.schema_updated",
    "database.undeleted",
    "data_source.content_updated",
    "data_source.schema_updated",
    "data_source.created",
    "data_source.moved",
    "data_source.deleted",
    "data_source.undeleted",
    "view.created",
    "view.updated",
    "view.deleted",
    "comment.created",
    "comment.deleted",
    "comment.updated",
    "file_upload.created",
    "file_upload.completed",
    "file_upload.expired",
    "file_upload.failed",
]


def _processor(payload: dict) -> IgnoredEventsWebhookProcessor:  # type: ignore[type-arg]
    return IgnoredEventsWebhookProcessor(
        WebhookEvent(trace_id="t", payload=payload, headers={})
    )


@pytest.mark.parametrize("event_type", NOTION_EVENTS)
async def test_every_notion_event_has_exactly_one_kind_of_handling(
    event_type: str, webhook_token: str
) -> None:
    payload = event(
        event_type, CHILD_PAGE_ID, "page", parent={"id": "db", "type": "database"}
    )
    matched = []
    for cls in PROCESSORS:
        processor = cls(WebhookEvent(trace_id="t", payload=payload, headers={}))
        if await processor.should_process_event(signed_event(payload, webhook_token)):
            matched.append(cls.__name__)
    assert matched, f"{event_type} would be answered with an error"
    ignored = "IgnoredEventsWebhookProcessor" in matched
    assert not (ignored and len(matched) > 1), matched


@pytest.mark.parametrize("event_type", ["view.updated", "file_upload.completed"])
async def test_unsynced_events_are_acknowledged(
    event_type: str, webhook_token: str
) -> None:
    payload = event(event_type, "x", "view")
    processor = _processor(payload)
    assert await processor.should_process_event(signed_event(payload, webhook_token))
    assert await processor.get_matching_kinds(processor.event) == []
    result = await processor.handle_event(payload, MagicMock())
    assert result.updated_raw_results == [] and result.deleted_raw_results == []


async def test_synced_events_are_not_swallowed() -> None:
    payload = event("page.created", CHILD_PAGE_ID, "page")
    processor = _processor(payload)
    assert not await processor.should_process_event(signed_event(payload, None))


async def test_forged_unsynced_events_are_rejected(webhook_token: str) -> None:
    payload = event("view.updated", "x", "view")
    forged = signed_event(payload, "attacker-token")
    assert not await _processor(payload).should_process_event(forged)
