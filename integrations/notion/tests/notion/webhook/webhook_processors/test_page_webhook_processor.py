from notion.config.selectors import NotionPageSelector
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from port_ocean.core.handlers.webhook.webhook_event import WebhookEvent

from notion.webhook.webhook_processors import page_webhook_processor
from notion.webhook.webhook_processors.page_webhook_processor import (
    PageWebhookProcessor,
)
from tests.notion.webhook.webhook_processors.test_abstract_webhook_processor import (
    signed_event,
)
from tests.payloads import CHILD_PAGE_ID, DATA_SOURCE_ID, event, page


def _processor(payload: dict) -> PageWebhookProcessor:  # type: ignore[type-arg]
    return PageWebhookProcessor(WebhookEvent(trace_id="t", payload=payload, headers={}))


@pytest.mark.parametrize(
    "event_type",
    [
        "page.created",
        "page.properties_updated",
        "page.content_updated",
        "page.moved",
        "page.deleted",
        "page.undeleted",
        "page.locked",
        "page.unlocked",
        "page.permissions_updated",
    ],
)
async def test_handles_every_page_event(event_type: str, webhook_token: str) -> None:
    payload = event(event_type, CHILD_PAGE_ID, "page")
    assert await _processor(payload).should_process_event(
        signed_event(payload, webhook_token)
    )


@pytest.mark.parametrize(
    "event_type", ["comment.created", "data_source.schema_updated"]
)
async def test_ignores_other_events(event_type: str) -> None:
    payload = event(event_type, CHILD_PAGE_ID, "page")
    assert not await _processor(payload).should_process_event(
        signed_event(payload, None)
    )


async def test_rejects_a_badly_signed_page_event(webhook_token: str) -> None:
    payload = event("page.created", CHILD_PAGE_ID, "page")
    forged = signed_event(payload, "attacker-token")
    assert not await _processor(payload).should_process_event(forged)


async def test_matches_the_page_kind() -> None:
    payload = event("page.created", CHILD_PAGE_ID, "page")
    processor = _processor(payload)
    assert await processor.get_matching_kinds(processor.event) == ["page"]


async def test_validate_payload_needs_type_and_entity_id() -> None:
    good = event("page.created", CHILD_PAGE_ID, "page")
    no_id = {**good, "entity": {"type": "page"}}
    assert await _processor(good).validate_payload(good)
    assert not await _processor(no_id).validate_payload(no_id)
    assert not await _processor(good).validate_payload({**good, "type": "page.nope"})


async def _handle(payload: dict, fetched: dict) -> tuple[list, list]:  # type: ignore[type-arg]
    client = MagicMock()
    client.send_api_request = AsyncMock(return_value=fetched)
    with patch.object(
        page_webhook_processor, "create_notion_client", return_value=client
    ):
        result = await _processor(payload).handle_event(payload, MagicMock())
    client.send_api_request.assert_awaited_once()
    assert client.send_api_request.await_args.args == (f"pages/{CHILD_PAGE_ID}",)
    return result.updated_raw_results, result.deleted_raw_results


async def test_status_change_upserts_the_refetched_page() -> None:
    payload = event("page.properties_updated", CHILD_PAGE_ID, "page")
    updated, deleted = await _handle(payload, page(status="Done"))
    assert updated == [page(status="Done")] and deleted == []


async def test_trashed_page_is_deleted() -> None:
    payload = event("page.deleted", CHILD_PAGE_ID, "page")
    updated, deleted = await _handle(payload, {**page(), "in_trash": True})
    assert updated == [] and deleted == [{"id": CHILD_PAGE_ID}]


async def test_lost_access_deletes_the_page() -> None:
    payload = event("page.permissions_updated", CHILD_PAGE_ID, "page")
    assert await _handle(payload, {}) == ([], [{"id": CHILD_PAGE_ID}])


async def test_delete_event_for_a_live_page_keeps_it() -> None:
    # Notion aggregates events: a delete undone within a minute can still arrive.
    payload = event("page.deleted", CHILD_PAGE_ID, "page")
    updated, deleted = await _handle(payload, page())
    assert updated == [page()] and deleted == []


def _narrowed(*data_source_ids: str) -> MagicMock:
    config = MagicMock()
    config.selector = NotionPageSelector.parse_obj(
        {"query": "true", "dataSourceIds": list(data_source_ids)}
    )
    return config


async def _handle_with(payload: dict, fetched: dict, config: MagicMock) -> tuple[list, list]:  # type: ignore[type-arg]
    client = MagicMock()
    client.send_api_request = AsyncMock(return_value=fetched)
    with patch.object(
        page_webhook_processor, "create_notion_client", return_value=client
    ):
        result = await _processor(payload).handle_event(payload, config)
    return result.updated_raw_results, result.deleted_raw_results


async def test_narrowed_resource_takes_pages_of_its_data_sources() -> None:
    payload = event("page.properties_updated", CHILD_PAGE_ID, "page")
    config = _narrowed(DATA_SOURCE_ID)
    assert await _handle_with(payload, page(), config) == ([page()], [])


async def test_narrowed_resource_removes_pages_of_other_data_sources() -> None:
    # Covers a page that moved out of the selected data source: it must leave
    # the scoped blueprint instead of keeping its old status there.
    payload = event("page.moved", CHILD_PAGE_ID, "page")
    assert await _handle_with(payload, page(), _narrowed("another-ds")) == (
        [],
        [{"id": CHILD_PAGE_ID}],
    )
