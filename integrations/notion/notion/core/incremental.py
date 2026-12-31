"""Incremental resync: list only what was edited since the cursor.

Notion rounds ``last_edited_time`` down to the minute and its search index
lags writes slightly, so the cursor is moved back by an overlap. Re-reading an
object is an idempotent upsert, while a too-small overlap silently drops edits.
"""

from datetime import UTC, datetime, timedelta
from port_ocean.core.ocean_types import RAW_ITEM

from notion.clients.models import DataSourceQuery, LastEditedFilter, OnOrAfter

OVERLAP = timedelta(minutes=5)


def edited_since(cursor: datetime) -> datetime:
    if cursor.tzinfo is None:
        cursor = cursor.replace(tzinfo=UTC)
    return cursor - OVERLAP


def edited_since_query(since: datetime) -> DataSourceQuery:
    """A data source query for rows edited on or after ``since``."""
    return DataSourceQuery(
        filter=LastEditedFilter(
            last_edited_time=OnOrAfter(on_or_after=since.isoformat())
        )
    )


def edited_on_or_after(item: RAW_ITEM, since: datetime) -> bool:
    edited = item.get("last_edited_time")
    if not edited:
        return False
    return datetime.fromisoformat(edited) >= since
