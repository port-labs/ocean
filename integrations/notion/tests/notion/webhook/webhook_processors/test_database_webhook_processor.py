from unittest.mock import AsyncMock, MagicMock, patch

from port_ocean.core.handlers.webhook.webhook_event import WebhookEvent

from notion.webhook.webhook_processors import database_webhook_processor
from notion.webhook.webhook_processors.database_webhook_processor import (
    DatabaseWebhookProcessor,
)
from tests.payloads import DATA_SOURCE_ID, DATABASE_ID, database, event


def _processor(payload: dict) -> DatabaseWebhookProcessor:  # type: ignore[type-arg]
    return DatabaseWebhookProcessor(
        WebhookEvent(trace_id="t", payload=payload, headers={})
    )


async def _handle(payload: dict, fetched: dict) -> tuple[list, list, tuple]:  # type: ignore[type-arg]
    client = MagicMock()
    client.send_api_request = AsyncMock(return_value=fetched)
    with patch.object(
        database_webhook_processor, "create_notion_client", return_value=client
    ):
        result = await _processor(payload).handle_event(payload, MagicMock())
    return (
        result.updated_raw_results,
        result.deleted_raw_results,
        client.send_api_request.await_args.args,
    )


async def test_database_event_refetches_the_database() -> None:
    payload = event("database.moved", DATABASE_ID, "database")
    assert await _processor(payload).validate_payload(payload)
    assert await _handle(payload, database()) == (
        [database()],
        [],
        (f"databases/{DATABASE_ID}",),
    )


async def test_new_data_source_refreshes_its_parent_database() -> None:
    payload = event(
        "data_source.created",
        DATA_SOURCE_ID,
        "data_source",
        parent={"id": DATABASE_ID, "type": "database"},
    )
    processor = _processor(payload)
    assert await processor.validate_payload(payload)
    assert await processor.get_matching_kinds(processor.event) == ["database"]
    updated, deleted, args = await _handle(payload, database())
    assert args == (f"databases/{DATABASE_ID}",) and updated == [database()]


async def test_data_source_event_without_a_database_parent_is_invalid() -> None:
    payload = event("data_source.created", DATA_SOURCE_ID, "data_source")
    assert not await _processor(payload).validate_payload(payload)
    other = event(
        "data_source.created",
        DATA_SOURCE_ID,
        "data_source",
        parent={"id": DATABASE_ID, "type": "page"},
    )
    assert not await _processor(other).validate_payload(other)


async def test_parent_without_a_type_is_the_database() -> None:
    # Notion's documented payload names the parent by id only.
    payload = event(
        "data_source.deleted", DATA_SOURCE_ID, "data_source", parent={"id": DATABASE_ID}
    )
    assert await _processor(payload).validate_payload(payload)
    _, _, args = await _handle(payload, database())
    assert args == (f"databases/{DATABASE_ID}",)


async def test_deleted_database_is_removed() -> None:
    payload = event("database.deleted", DATABASE_ID, "database")
    updated, deleted, _ = await _handle(payload, {**database(), "in_trash": True})
    assert updated == [] and deleted == [{"id": DATABASE_ID}]


async def test_moved_data_source_refreshes_its_new_database() -> None:
    payload = event(
        "data_source.moved",
        DATA_SOURCE_ID,
        "data_source",
        parent={"id": DATABASE_ID, "type": "database"},
    )
    assert await _processor(payload).validate_payload(payload)
    updated, _, args = await _handle(payload, database())
    assert args == (f"databases/{DATABASE_ID}",) and updated == [database()]
