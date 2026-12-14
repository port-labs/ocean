import json
import time
from datetime import datetime
from typing import Any
import uuid

from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import (
    LakehouseDataEntry,
    LakehouseDataEntryBatch,
    LakehouseEventType,
)
from port_ocean.core.utils.json_compat import make_json_compatible

# Stay below typical lake/write ingest POST limit (150 MiB) with headroom.
_DEFAULT_MAX_SIZE_BYTES = 140 * 1024 * 1024
_POST_BODY_SAFETY_MARGIN_BYTES = 256 * 1024
_DEFAULT_MAX_BUFFER_COUNT = 50
# Conservative placeholders so JSON size estimates match outgoing POST bodies.
_ESTIMATE_EXTRACTION_TIMESTAMP_MS = 1_700_000_000_000
_ESTIMATE_EVENT_ID = "00000000-0000-0000-0000-000000000000"


def _post_byte_limit(max_size_bytes: int) -> int:
    return max(0, max_size_bytes - _POST_BODY_SAFETY_MARGIN_BYTES)


def _serialize_entry(entry: LakehouseDataEntry) -> dict[str, Any]:
    entry_data: dict[str, Any] = {
        "request": make_json_compatible(entry["request"]),
        "response": make_json_compatible(entry["response"]),
        "items": make_json_compatible(entry["items"]),
        "metadata": {
            "operation": entry["metadata"]["operation"].value,
            "extractionTimestamp": entry["metadata"]["extraction_timestamp"],
            "resourceIndex": entry["metadata"]["resource_index"],
            "selectorHash": entry["metadata"].get("selector_hash"),
        },
    }
    if resource_id := entry["metadata"].get("resource_id"):
        entry_data["metadata"]["resourceId"] = resource_id
    if environment_data := entry.get("environment_data"):
        entry_data["environment_data"] = make_json_compatible(environment_data)
    return entry_data


def _post_body_size_bytes(
    *,
    kind: str,
    event_type: LakehouseEventType,
    resync_start_time: datetime | Any | None,
    data: list[LakehouseDataEntry],
) -> int:
    """Match ``post_integration_raw_data_batch`` JSON shape (default ``json.dumps``).

    Uses fixed extraction timestamp and event id so estimates are conservative
    relative to real flush POSTs (which always set both).
    """
    body: dict[str, Any] = {
        "kind": kind,
        "eventType": event_type.value,
        "extractionTimestamp": _ESTIMATE_EXTRACTION_TIMESTAMP_MS,
        "eventId": _ESTIMATE_EVENT_ID,
        "data": [_serialize_entry(entry) for entry in data],
    }
    if resync_start_time is not None:
        body["resyncStartTime"] = resync_start_time.isoformat()
    return len(json.dumps(body).encode("utf-8"))


class LakehouseBuffer:
    """Accumulates raw items per kind and flushes them to the lakehouse in
    time-bounded, size-bounded, and count-bounded batches.

    A single instance covers exactly one kind within one resync.  Items are
    flushed automatically when any condition is met:
      - ``flush_interval_seconds`` have elapsed since the last flush, OR
      - the serialized POST body size of the buffer reaches ``max_size_bytes``, OR
      - the number of buffered items reaches ``max_buffer_count``.

    A flush may send multiple POSTs so each request stays under the ingest
    body size budget.  Oversized ``items`` lists are split before buffering.

    Flushing is also forced unconditionally when ``flush()`` is called at the
    end of the kind.  Empty flushes are skipped so no unnecessary HTTP requests
    are made.

    When ``fatal=False`` (the default, used in ocean-core / non-DSP mode) a
    flush failure is logged as a warning and the buffer is discarded so the
    resync can continue — lake writes are supplementary in this mode and entity
    upserts still go through the standard ocean-core path.  Set ``fatal=True``
    in DSP mode, where the lake write is the only data-delivery path and a
    failure must propagate.
    """

    def __init__(
        self,
        sync_id: str,
        kind: str,
        resync_start_time: Any,
        flush_interval_seconds: float = 10.0,
        max_size_bytes: int = _DEFAULT_MAX_SIZE_BYTES,
        max_buffer_count: int = _DEFAULT_MAX_BUFFER_COUNT,
        event_type: LakehouseEventType = LakehouseEventType.RESYNC,
        fatal: bool = False,
    ) -> None:
        self._flush_interval = flush_interval_seconds
        self._max_size_bytes = max_size_bytes
        self._post_byte_limit = _post_byte_limit(max_size_bytes)
        self._max_buffer_count = max_buffer_count
        self._buffer: list[LakehouseDataEntry] = []
        self._last_flush_at: float | None = None
        self.sync_id = sync_id
        self.kind = kind
        self.resync_start_time = resync_start_time
        self.event_type = event_type
        self._fatal = fatal

    def _buffer_post_size_bytes(self) -> int:
        if not self._buffer:
            return 0
        return _post_body_size_bytes(
            kind=self.kind,
            event_type=self.event_type,
            resync_start_time=self.resync_start_time,
            data=self._buffer,
        )

    def _entry_post_size_bytes(self, entry: LakehouseDataEntry) -> int:
        return _post_body_size_bytes(
            kind=self.kind,
            event_type=self.event_type,
            resync_start_time=self.resync_start_time,
            data=[entry],
        )

    def _split_entry_by_items(self, entry: LakehouseDataEntry) -> list[LakehouseDataEntry]:
        items = entry.get("items") or []
        if len(items) <= 1 or self._post_byte_limit <= 0:
            return [entry]
        if self._entry_post_size_bytes(entry) <= self._post_byte_limit:
            return [entry]

        pieces: list[LakehouseDataEntry] = []
        current: list[Any] = []
        for item in items:
            candidate: LakehouseDataEntry = {**entry, "items": current + [item]}
            if current and self._entry_post_size_bytes(candidate) > self._post_byte_limit:
                pieces.append({**entry, "items": list(current)})
                current = [item]
            else:
                current = current + [item]
        if current:
            pieces.append({**entry, "items": list(current)})
        result = pieces or [entry]
        if len(result) == 1 and self._entry_post_size_bytes(result[0]) > self._post_byte_limit:
            logger.warning(
                f"Single lakehouse entry for kind '{self.kind}' exceeds POST size budget"
                f" ({self._entry_post_size_bytes(result[0])} bytes > {self._post_byte_limit});"
                f" ingest may still return 413"
            )
        return result

    def _chunk_entries(
        self, entries: list[LakehouseDataEntry]
    ) -> list[list[LakehouseDataEntry]]:
        if not entries or self._post_byte_limit <= 0:
            return [list(entries)] if entries else []

        chunks: list[list[LakehouseDataEntry]] = []
        current: list[LakehouseDataEntry] = []
        for entry in entries:
            prospective = current + [entry]
            size = _post_body_size_bytes(
                kind=self.kind,
                event_type=self.event_type,
                resync_start_time=self.resync_start_time,
                data=prospective,
            )
            if current and size > self._post_byte_limit:
                chunks.append(current)
                current = [entry]
            else:
                current = prospective
        if current:
            chunks.append(current)
        return chunks

    async def _send_entries(self, data: list[LakehouseDataEntry]) -> None:
        expanded: list[LakehouseDataEntry] = []
        for entry in data:
            expanded.extend(self._split_entry_by_items(entry))
        for chunk in self._chunk_entries(expanded):
            event = LakehouseDataEntryBatch(
                event_id=str(uuid.uuid4()),
                type=self.event_type.value,
                kind=self.kind,
                event_type=self.event_type,
                resync_start_time=self.resync_start_time,
                extraction_timestamp=int(time.time() * 1000),
                data=chunk,
            )
            await ocean.port_client.post_integration_raw_data_batch(
                self.sync_id,
                event,
            )

    async def flush(self) -> None:
        if not self._buffer:
            return
        size_mb = self._buffer_post_size_bytes() / (1024 * 1024)
        logger.debug(
            f"Flushing {len(self._buffer)} buffered batch items to lakehouse"
            f" (~{size_mb:.1f} MB)"
        )
        entries = self._buffer
        self._buffer = []
        try:
            await self._send_entries(entries)
        except Exception as e:
            logger.warning(
                f"Failed to flush lakehouse buffer for kind '{self.kind}': {e}. "
                f"Discarding {len(entries)} buffered items."
            )
            if self._fatal:
                raise
        self._last_flush_at = time.monotonic()

    async def _append_piece(self, entry: LakehouseDataEntry) -> None:
        limit = self._post_byte_limit
        if self._buffer:
            prospective = _post_body_size_bytes(
                kind=self.kind,
                event_type=self.event_type,
                resync_start_time=self.resync_start_time,
                data=self._buffer + [entry],
            )
            if prospective > limit:
                await self.flush()

        if not self._buffer and self._entry_post_size_bytes(entry) > limit:
            try:
                await self._send_entries([entry])
            except Exception as e:
                logger.warning(
                    f"Failed to flush lakehouse buffer for kind '{self.kind}': {e}."
                )
                if self._fatal:
                    raise
            return

        self._buffer.append(entry)

        now = time.monotonic()
        if self._last_flush_at is None:
            self._last_flush_at = now

        interval_exceeded = now - self._last_flush_at >= self._flush_interval
        body_size = self._buffer_post_size_bytes()
        size_exceeded = body_size >= limit
        count_exceeded = len(self._buffer) >= self._max_buffer_count

        if interval_exceeded or size_exceeded or count_exceeded:
            if size_exceeded:
                logger.debug(
                    f"Lakehouse buffer size cap reached"
                    f" ({body_size / (1024 * 1024):.1f} MB >= "
                    f"{limit / (1024 * 1024):.0f} MB), flushing"
                )
            if count_exceeded:
                logger.bind(local_only=True).info(
                    f"Lakehouse buffer count cap reached"
                    f" ({len(self._buffer)} >= {self._max_buffer_count}), flushing"
                )
            await self.flush()

    async def add(self, batch_items: LakehouseDataEntry) -> None:
        """Append items to the buffer, flushing if the interval or size cap is reached."""
        for piece in self._split_entry_by_items(batch_items):
            await self._append_piece(piece)