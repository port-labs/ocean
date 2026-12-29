"""Notion webhook events that change a data source or its property schema.
``data_source.content_updated`` (rows changed) refreshes the data source's
``last_edited_time``; the rows themselves arrive as page events."""

DATA_SOURCE_EVENTS = frozenset(
    {
        "data_source.created",
        "data_source.schema_updated",
        "data_source.content_updated",
        "data_source.moved",
        "data_source.deleted",
        "data_source.undeleted",
    }
)
# A new or restored database brings its data sources with it, and Notion sends
# no data_source.created for them: only the database event.
DATABASE_WITH_DATA_SOURCES_EVENTS = frozenset(
    {"database.created", "database.undeleted"}
)
