from notion.core.exporters.data_source import (
    DataSourceExporter,
    ListDataSourceOptions,
    SingleDataSourceOptions,
)
from tests.helpers import FakeNotion, as_client, collect
from tests.payloads import DATA_SOURCE_ID, data_source


async def test_searches_data_sources_and_drops_trashed_ones() -> None:
    trashed = {**data_source("ds-trashed"), "in_trash": True}
    fake = FakeNotion(paginated={"search": [[data_source(), trashed]]})
    batches = await collect(
        DataSourceExporter(as_client(fake)).get_resources(ListDataSourceOptions())
    )
    assert batches == [[data_source()]]
    endpoint, kwargs = fake.calls[0]
    assert endpoint == "search"
    assert kwargs["method"] == "POST"
    assert kwargs["json"] == {"filter": {"property": "object", "value": "data_source"}}


async def test_gets_one_data_source() -> None:
    fake = FakeNotion(single={f"data_sources/{DATA_SOURCE_ID}": data_source()})
    exporter = DataSourceExporter(as_client(fake))
    result = await exporter.get_resource(
        SingleDataSourceOptions(data_source_id=DATA_SOURCE_ID)
    )
    assert result["properties"]["Status"]["type"] == "status"
