from notion.core.exporters.page import ListPageOptions, PageExporter, SinglePageOptions
from tests.helpers import FakeNotion, as_client, collect
from tests.payloads import CHILD_PAGE_ID, DATA_SOURCE_ID, page, workspace_page


async def test_searches_every_page_by_default() -> None:
    trashed = {**page("p-trashed"), "in_trash": True}
    fake = FakeNotion(paginated={"search": [[page(), trashed, workspace_page()]]})
    batches = await collect(
        PageExporter(as_client(fake)).get_resources(ListPageOptions())
    )
    assert batches == [[page(), workspace_page()]]
    endpoint, kwargs = fake.calls[0]
    assert (endpoint, kwargs["method"]) == ("search", "POST")
    assert kwargs["json"] == {"filter": {"property": "object", "value": "page"}}


async def test_queries_only_selected_data_sources() -> None:
    query = f"data_sources/{DATA_SOURCE_ID}/query"
    fake = FakeNotion(paginated={query: [[page()]], "data_sources/ds-2/query": []})
    options = ListPageOptions(data_source_ids=[DATA_SOURCE_ID, "ds-2"])
    batches = await collect(PageExporter(as_client(fake)).get_resources(options))
    assert batches == [[page()]]
    assert [endpoint for endpoint, _ in fake.calls] == [
        query,
        "data_sources/ds-2/query",
    ]
    assert all(kwargs["method"] == "POST" for _, kwargs in fake.calls)


async def test_gets_one_page_with_its_status() -> None:
    fake = FakeNotion(single={f"pages/{CHILD_PAGE_ID}": page(status="Done")})
    exporter = PageExporter(as_client(fake))
    result = await exporter.get_resource(SinglePageOptions(page_id=CHILD_PAGE_ID))
    assert result["properties"]["Status"]["status"]["name"] == "Done"
