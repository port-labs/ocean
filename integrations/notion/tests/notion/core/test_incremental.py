from datetime import UTC, datetime

from notion.core.exporters.data_source import (
    DataSourceExporter,
    ListDataSourceOptions,
)
from notion.core.exporters.page import ListPageOptions, PageExporter
from notion.core.incremental import edited_on_or_after, edited_since
from tests.helpers import FakeNotion, as_client, collect
from tests.payloads import DATA_SOURCE_ID, data_source, page, workspace_page

# page() was edited 2026-12-21T10:00Z.
CURSOR = datetime(2026, 12, 21, 10, 3, tzinfo=UTC)
NEWEST_FIRST = {"direction": "descending", "timestamp": "last_edited_time"}


def test_cursor_moves_back_by_the_overlap() -> None:
    assert edited_since(CURSOR) == datetime(2026, 12, 21, 9, 58, tzinfo=UTC)


def test_a_naive_cursor_is_utc() -> None:
    assert edited_since(CURSOR.replace(tzinfo=None)) == edited_since(CURSOR)


def test_items_without_an_edit_time_are_not_recent() -> None:
    assert not edited_on_or_after({}, CURSOR)


async def test_searches_pages_newest_first_and_stops_at_older_ones() -> None:
    older = {**workspace_page(), "last_edited_time": "2026-12-03T10:00:00.000Z"}
    fake = FakeNotion(paginated={"search": [[page(), older], [workspace_page("p-3")]]})
    options = ListPageOptions(edited_since=CURSOR)
    batches = await collect(PageExporter(as_client(fake)).get_resources(options))
    assert batches == [[page()]]
    _, kwargs = fake.calls[0]
    assert kwargs["json"]["sort"] == NEWEST_FIRST
    assert kwargs["json"]["filter"] == {"property": "object", "value": "page"}


async def test_filters_selected_data_sources_by_edit_time() -> None:
    query = f"data_sources/{DATA_SOURCE_ID}/query"
    fake = FakeNotion(paginated={query: [[page()]]})
    options = ListPageOptions(data_source_ids=[DATA_SOURCE_ID], edited_since=CURSOR)
    batches = await collect(PageExporter(as_client(fake)).get_resources(options))
    assert batches == [[page()]]
    endpoint, kwargs = fake.calls[0]
    assert endpoint == query
    assert kwargs["json"] == {
        "filter": {
            "timestamp": "last_edited_time",
            "last_edited_time": {"on_or_after": "2026-12-21T09:58:00+00:00"},
        }
    }


async def test_incremental_page_runs_are_not_cached_as_the_full_listing() -> None:
    older = {**workspace_page(), "last_edited_time": "2026-12-03T10:00:00.000Z"}
    fake = FakeNotion(paginated={"search": [[page(), older]]})
    exporter = PageExporter(as_client(fake))
    await collect(exporter.get_resources(ListPageOptions(edited_since=CURSOR)))
    full = await collect(exporter.get_resources(ListPageOptions()))
    assert full == [[page(), older]]


async def test_searches_data_sources_newest_first_and_stops_at_older_ones() -> None:
    recent = {**data_source("ds-new"), "last_edited_time": "2026-12-21T10:01:00.000Z"}
    fake = FakeNotion(paginated={"search": [[recent, data_source()], [recent]]})
    options = ListDataSourceOptions(edited_since=CURSOR)
    batches = await collect(DataSourceExporter(as_client(fake)).get_resources(options))
    assert batches == [[recent]]
    assert fake.calls[0][1]["json"]["sort"] == NEWEST_FIRST
