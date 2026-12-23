from datetime import datetime, UTC
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from port_ocean.clients.port.mixins.integrations import IntegrationClientMixin
from port_ocean.core.integrations.mixins.lakehouse_buffer import LakehouseBuffer
from port_ocean.core.models import LakehouseEventType, LakehouseOperation


def _make_buffer(*, fatal: bool = False) -> LakehouseBuffer:
    buffer = LakehouseBuffer(
        sync_id="sync-123",
        kind="file",
        resync_start_time=None,
        fatal=fatal,
    )
    buffer._buffer = [{"items": [{"id": "1"}]}]
    buffer._current_size_bytes = 100
    return buffer


@pytest.mark.asyncio
async def test_flush_non_fatal_swallows_connect_error_and_clears_buffer() -> None:
    buffer = _make_buffer(fatal=False)

    with patch(
        "port_ocean.core.integrations.mixins.lakehouse_buffer.ocean"
    ) as mock_ocean:
        mock_ocean.port_client.post_integration_raw_data_batch = AsyncMock(
            side_effect=httpx.ConnectError("connection refused")
        )

        await buffer.flush()

    assert buffer._buffer == []
    assert buffer._current_size_bytes == 0
    mock_ocean.port_client.post_integration_raw_data_batch.assert_awaited_once()


@pytest.mark.asyncio
async def test_flush_fatal_reraises_connect_error() -> None:
    buffer = _make_buffer(fatal=True)

    with patch(
        "port_ocean.core.integrations.mixins.lakehouse_buffer.ocean"
    ) as mock_ocean:
        mock_ocean.port_client.post_integration_raw_data_batch = AsyncMock(
            side_effect=httpx.ConnectError("connection refused")
        )

        with pytest.raises(httpx.ConnectError):
            await buffer.flush()

    mock_ocean.port_client.post_integration_raw_data_batch.assert_awaited_once()


@pytest.mark.asyncio
async def test_add_handles_datetime_in_items() -> None:
    buffer = LakehouseBuffer(
        sync_id="sync-123",
        kind="file",
        resync_start_time=None,
    )
    entry = {
        "request": {},
        "response": {},
        "metadata": {
            "operation": LakehouseOperation.UPSERT,
            "resource_index": 0,
            "extraction_timestamp": 123,
        },
        "items": [{"id": "1", "created_at": datetime(2024, 1, 1, tzinfo=UTC)}],
    }

    with patch(
        "port_ocean.core.integrations.mixins.lakehouse_buffer.ocean"
    ) as mock_ocean:
        mock_ocean.port_client.post_integration_raw_data_batch = AsyncMock()

        await buffer.add(entry)

    assert buffer._current_size_bytes > 0
    assert len(buffer._buffer) == 1


def _make_port_client_for_flush() -> IntegrationClientMixin:
    auth = MagicMock()
    auth.headers = AsyncMock(return_value={"Authorization": "Bearer test-token"})
    auth.integration_type = "github"

    client = MagicMock()
    client.post = AsyncMock()
    client.post.return_value = MagicMock(status_code=200, is_error=False)

    integration_client = IntegrationClientMixin(
        integration_identifier="test-integration",
        integration_version="1.0.0",
        auth=auth,
        client=client,
    )
    integration_client.get_ingest_attributes = AsyncMock(  # type: ignore[method-assign]
        return_value={"ingestUrl": "https://api.example.com"}
    )
    return integration_client


@pytest.mark.asyncio
async def test_flush_serializes_datetime_in_items() -> None:
    buffer = LakehouseBuffer(
        sync_id="sync-123",
        kind="file",
        resync_start_time=None,
    )
    created_at = datetime(2024, 1, 1, tzinfo=UTC)
    entry = {
        "request": {},
        "response": {},
        "metadata": {
            "operation": LakehouseOperation.UPSERT,
            "resource_index": 0,
            "extraction_timestamp": 123,
        },
        "items": [{"id": "1", "created_at": created_at}],
    }
    port_client = _make_port_client_for_flush()

    with (
        patch(
            "port_ocean.core.integrations.mixins.lakehouse_buffer.ocean"
        ) as mock_ocean,
        patch("port_ocean.clients.port.mixins.integrations.handle_port_status_code"),
    ):
        mock_ocean.port_client = port_client
        await buffer.add(entry)
        await buffer.flush()

    port_client.client.post.assert_awaited_once()
    body: dict[str, Any] = port_client.client.post.call_args.kwargs["json"]
    assert body["data"][0]["items"][0]["created_at"] == created_at.isoformat()
    assert buffer._buffer == []
    assert buffer._current_size_bytes == 0


@pytest.mark.asyncio
async def test_flush_includes_extract_duration_ms() -> None:
    buffer = LakehouseBuffer(
        sync_id="sync-123",
        kind="file",
        resync_start_time=None,
    )
    entry = {
        "request": {},
        "response": {},
        "metadata": {
            "operation": LakehouseOperation.UPSERT,
            "resource_index": 0,
            "extraction_timestamp": 123,
        },
        "items": [{"id": "1"}],
    }

    with patch(
        "port_ocean.core.integrations.mixins.lakehouse_buffer.ocean"
    ) as mock_ocean:
        mock_ocean.port_client.post_integration_raw_data_batch = AsyncMock()
        await buffer.add(entry, extract_duration_sec=1.234)
        await buffer.flush()

    posted_event = mock_ocean.port_client.post_integration_raw_data_batch.await_args.args[1]
    assert posted_event["extract_duration_ms"] == 1234
    assert buffer._pending_extract_duration_sec == 0


@pytest.mark.asyncio
async def test_flush_always_includes_extract_duration_ms_even_when_zero() -> None:
    buffer = LakehouseBuffer(
        sync_id="sync-123",
        kind="file",
        resync_start_time=None,
    )
    entry = {
        "request": {},
        "response": {},
        "metadata": {
            "operation": LakehouseOperation.UPSERT,
            "resource_index": 0,
            "extraction_timestamp": 123,
        },
        "items": [{"id": "1"}],
    }

    with patch(
        "port_ocean.core.integrations.mixins.lakehouse_buffer.ocean"
    ) as mock_ocean:
        mock_ocean.port_client.post_integration_raw_data_batch = AsyncMock()
        await buffer.add(entry)
        await buffer.flush()

    posted_event = mock_ocean.port_client.post_integration_raw_data_batch.await_args.args[1]
    assert posted_event["extract_duration_ms"] == 0


@pytest.mark.asyncio
async def test_flush_non_fatal_succeeds_normally() -> None:
    buffer = _make_buffer(fatal=False)

    with patch(
        "port_ocean.core.integrations.mixins.lakehouse_buffer.ocean"
    ) as mock_ocean:
        mock_ocean.port_client.post_integration_raw_data_batch = AsyncMock()

        await buffer.flush()

    assert buffer._buffer == []
    assert buffer._current_size_bytes == 0
    mock_ocean.port_client.post_integration_raw_data_batch.assert_awaited_once()


def _entry(item_id: str, payload: str = "") -> Any:
    return {"items": [{"id": item_id, "payload": payload}]}


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _posted_args(post: AsyncMock) -> Any:
    assert post.await_args is not None
    return post.await_args.args


async def _add_all(buffer: LakehouseBuffer, entries: list[Any]) -> AsyncMock:
    with patch(
        "port_ocean.core.integrations.mixins.lakehouse_buffer.ocean"
    ) as mock_ocean:
        post = AsyncMock()
        mock_ocean.port_client.post_integration_raw_data_batch = post
        for entry in entries:
            await buffer.add(entry)
    return post


@pytest.mark.asyncio
async def test_add_does_not_flush_below_every_threshold() -> None:
    buffer = LakehouseBuffer("sync-1", "repo", None, max_buffer_count=10)

    post = await _add_all(buffer, [_entry("1"), _entry("2")])

    post.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_flushes_when_count_cap_is_reached() -> None:
    buffer = LakehouseBuffer("sync-1", "repo", None, max_buffer_count=3)

    post = await _add_all(buffer, [_entry("1"), _entry("2"), _entry("3")])

    post.assert_awaited_once()
    event = _posted_args(post)[1]
    assert [e["items"][0]["id"] for e in event["data"]] == ["1", "2", "3"]
    assert buffer._buffer == []


@pytest.mark.asyncio
async def test_add_flushes_when_size_cap_is_reached() -> None:
    buffer = LakehouseBuffer("sync-1", "repo", None, max_size_bytes=200)

    post = await _add_all(buffer, [_entry("1"), _entry("2", payload="x" * 500)])

    post.assert_awaited_once()
    assert len(_posted_args(post)[1]["data"]) == 2


@pytest.mark.asyncio
async def test_add_flushes_when_interval_elapsed() -> None:
    clock = _Clock()
    buffer = LakehouseBuffer("sync-1", "repo", None, flush_interval_seconds=10.0)

    with (
        patch(
            "port_ocean.core.integrations.mixins.lakehouse_buffer.time.monotonic",
            clock,
        ),
        patch(
            "port_ocean.core.integrations.mixins.lakehouse_buffer.ocean"
        ) as mock_ocean,
    ):
        post = AsyncMock()
        mock_ocean.port_client.post_integration_raw_data_batch = post

        await buffer.add(_entry("1"))
        clock.now += 5
        await buffer.add(_entry("2"))
        post.assert_not_awaited()

        clock.now += 6
        await buffer.add(_entry("3"))

    post.assert_awaited_once()
    assert len(_posted_args(post)[1]["data"]) == 3


@pytest.mark.asyncio
async def test_flush_skips_the_request_when_the_buffer_is_empty() -> None:
    buffer = LakehouseBuffer("sync-1", "repo", None)

    with patch(
        "port_ocean.core.integrations.mixins.lakehouse_buffer.ocean"
    ) as mock_ocean:
        post = AsyncMock()
        mock_ocean.port_client.post_integration_raw_data_batch = post
        await buffer.flush()

    post.assert_not_awaited()


@pytest.mark.asyncio
async def test_forced_flush_sends_a_batch_describing_the_kind_and_event_type() -> None:
    buffer = LakehouseBuffer("sync-9", "repo", None, max_buffer_count=50)

    with patch(
        "port_ocean.core.integrations.mixins.lakehouse_buffer.ocean"
    ) as mock_ocean:
        post = AsyncMock()
        mock_ocean.port_client.post_integration_raw_data_batch = post
        await buffer.add(_entry("1"))
        await buffer.flush()

    sync_id, event = _posted_args(post)
    assert sync_id == "sync-9"
    assert event["kind"] == "repo"
    assert event["event_type"] == LakehouseEventType.RESYNC
    assert event["event_id"]
    assert isinstance(event["extraction_timestamp"], int)
