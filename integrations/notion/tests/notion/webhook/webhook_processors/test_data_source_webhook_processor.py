from unittest.mock import AsyncMock, MagicMock, patch

from port_ocean.core.handlers.webhook.webhook_event import WebhookEvent

from notion.webhook.webhook_processors import data_source_webhook_processor
from notion.webhook.webhook_processors.data_source_webhook_processor import (
    DataSourceWebhookProcessor,
)
from tests.payloads import DATA_SOURCE_ID, DATABASE_ID, data_source, database, event


def _processor(payload: dict) -> DataSourceWebhookProcessor:  # type: ignore[type-arg]
    return DataSourceWebhookProcessor(
        WebhookEvent(trace_id="t", payload=payload, headers={})
    )


async def _handle(payload: dict, fetched: dict) -> tuple[list, list]:  # type: ignore[type-arg]
    client = MagicMock()
    client.send_api_request = AsyncMock(return_value=fetched)
    with patch.object(
        data_source_webhook_processor, "create_notion_client", return_value=client
    ):
        result = await _processor(payload).handle_event(payload, MagicMock())
    assert client.send_api_request.await_args.args == (
        f"data_sources/{DATA_SOURCE_ID}",
    )
    return result.updated_raw_results, result.deleted_raw_results


async def test_schema_change_upserts_the_refetched_data_source() -> None:
    payload = event("data_source.schema_updated", DATA_SOURCE_ID, "data_source")
    processor = _processor(payload)
    assert processor._handles(payload)
    assert await processor.get_matching_kinds(processor.event) == ["data-source"]
    assert await _handle(payload, data_source()) == ([data_source()], [])


async def test_deleted_data_source_is_removed() -> None:
    payload = event("data_source.deleted", DATA_SOURCE_ID, "data_source")
    assert await _handle(payload, {}) == ([], [{"id": DATA_SOURCE_ID}])


async def test_row_changes_refresh_the_data_source() -> None:
    payload = event("data_source.content_updated", DATA_SOURCE_ID, "data_source")
    assert _processor(payload)._handles(payload)
    assert await _handle(payload, data_source()) == ([data_source()], [])


async def test_new_database_brings_its_data_sources() -> None:
    # Notion sends only database.created for a new database, no data_source.created.
    payload = event("database.created", DATABASE_ID, "database")
    client = MagicMock()
    responses = {
        f"databases/{DATABASE_ID}": database(),
        f"data_sources/{DATA_SOURCE_ID}": data_source(),
    }
    client.send_api_request = AsyncMock(
        side_effect=lambda endpoint, **_: responses[endpoint]
    )
    with patch.object(
        data_source_webhook_processor, "create_notion_client", return_value=client
    ):
        processor = _processor(payload)
        assert processor._handles(payload)
        result = await processor.handle_event(payload, MagicMock())
    assert result.updated_raw_results == [data_source()]
    assert result.deleted_raw_results == []
