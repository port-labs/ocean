from notion.core.exporters.data_source import (
    DataSourceExporter,
    ListDataSourceOptions,
)
from notion.core.exporters.database import (
    DatabaseExporter,
    ListDatabaseOptions,
    SingleDatabaseOptions,
)
from tests.helpers import FakeNotion, as_client, collect
from tests.payloads import DATABASE_ID, data_source, database


async def test_finds_databases_through_their_data_sources_once_each() -> None:
    # Two data sources of the same database, and one of a trashed database.
    other = {
        **data_source("ds-2"),
        "parent": {"type": "database_id", "database_id": "db-trashed"},
    }
    fake = FakeNotion(
        paginated={"search": [[data_source(), data_source("ds-1b")], [other]]},
        single={
            f"databases/{DATABASE_ID}": database(),
            "databases/db-trashed": {**database("db-trashed"), "in_trash": True},
        },
    )
    batches = await collect(
        DatabaseExporter(as_client(fake)).get_resources(ListDatabaseOptions())
    )
    assert batches == [[database()]]
    fetched = [
        endpoint for endpoint, _ in fake.calls if endpoint.startswith("databases/")
    ]
    assert fetched == [f"databases/{DATABASE_ID}", "databases/db-trashed"]


async def test_gets_one_database() -> None:
    fake = FakeNotion(single={f"databases/{DATABASE_ID}": database()})
    exporter = DatabaseExporter(as_client(fake))
    result = await exporter.get_resource(SingleDatabaseOptions(database_id=DATABASE_ID))
    assert result["data_sources"][0]["name"] == "Tasks"


async def test_reuses_the_data_sources_listed_in_this_resync() -> None:
    fake = FakeNotion(
        paginated={"search": [[data_source()]]},
        single={f"databases/{DATABASE_ID}": database()},
    )
    client = as_client(fake)
    await collect(DataSourceExporter(client).get_resources(ListDataSourceOptions()))
    await collect(DatabaseExporter(client).get_resources(ListDatabaseOptions()))
    assert [endpoint for endpoint, _ in fake.calls] == [
        "search",
        f"databases/{DATABASE_ID}",
    ]
