"""Notion webhook events that change a database container."""

DATABASE_EVENTS = frozenset(
    {
        "database.created",
        "database.moved",
        "database.deleted",
        "database.undeleted",
        # Sent to subscriptions on API versions before 2025-09-03.
        "database.content_updated",
        "database.schema_updated",
    }
)
# Adding, moving or removing a data source changes the parent database's
# data_sources. ``data_source.moved`` names only the new parent, so the old
# parent's list is corrected by the next resync.
DATA_SOURCE_LIFECYCLE_EVENTS = frozenset(
    {
        "data_source.created",
        "data_source.moved",
        "data_source.deleted",
        "data_source.undeleted",
    }
)
