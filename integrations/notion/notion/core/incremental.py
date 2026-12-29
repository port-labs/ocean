"""Incremental resync: list only what was edited since the cursor.

Notion rounds ``last_edited_time`` down to the minute and its search index
lags writes slightly, so the cursor is moved back by an overlap. Re-reading an
object is an idempotent upsert, while a too-small overlap silently drops edits.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from port_ocean.core.ocean_types import RAW_ITEM

OVERLAP = timedelta(minutes=5)

# Search can sort by last_edited_time only, which is what lets it stop early.
NEWEST_FIRST = {"sort": {"direction": "descending", "timestamp": "last_edited_time"}}


def edited_since(cursor: datetime) -> datetime:
    if cursor.tzinfo is None:
        cursor = cursor.replace(tzinfo=UTC)
    return cursor - OVERLAP


def edited_since_filter(since: datetime) -> dict[str, Any]:
    """A data source query filter for rows edited on or after ``since``."""
    return {
        "filter": {
            "timestamp": "last_edited_time",
            "last_edited_time": {"on_or_after": since.isoformat()},
        }
    }


def edited_on_or_after(item: RAW_ITEM, since: datetime) -> bool:
    edited = item.get("last_edited_time")
    if not edited:
        return False
    return datetime.fromisoformat(edited) >= since
