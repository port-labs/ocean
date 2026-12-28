from notion.core.exporters.comment import (
    CommentExporter,
    ListCommentOptions,
    SingleCommentOptions,
)
from notion.core.exporters.page import ListPageOptions, PageExporter
from tests.helpers import FakeNotion, as_client, collect
from tests.payloads import CHILD_PAGE_ID, COMMENT_ID, PAGE_ID, comment, page


async def test_lists_comments_per_page_and_tags_the_page() -> None:
    fake = FakeNotion(
        paginated={
            "search": [[page(), page(PAGE_ID)]],
            "comments": [[comment()]],
        }
    )
    batches = await collect(
        CommentExporter(as_client(fake)).get_resources(ListCommentOptions())
    )
    assert batches == [
        [{**comment(), "__page_id": CHILD_PAGE_ID}],
        [{**comment(), "__page_id": PAGE_ID}],
    ]
    comment_calls = [
        kwargs for endpoint, kwargs in fake.calls if endpoint == "comments"
    ]
    assert [c["params"] for c in comment_calls] == [
        {"block_id": CHILD_PAGE_ID},
        {"block_id": PAGE_ID},
    ]
    assert all(c["capability"] == "Read comments" for c in comment_calls)


async def test_get_one_uses_the_known_page_or_the_parent() -> None:
    fake = FakeNotion(single={f"comments/{COMMENT_ID}": comment()})
    exporter = CommentExporter(as_client(fake))

    known = await exporter.get_resource(
        SingleCommentOptions(comment_id=COMMENT_ID, page_id="from-webhook")
    )
    from_parent = await exporter.get_resource(
        SingleCommentOptions(comment_id=COMMENT_ID)
    )

    assert known["__page_id"] == "from-webhook"
    assert from_parent["__page_id"] == CHILD_PAGE_ID


async def test_get_one_missing_comment_is_empty() -> None:
    exporter = CommentExporter(as_client(FakeNotion()))
    assert await exporter.get_resource(SingleCommentOptions(comment_id="gone")) == {}


async def test_reuses_the_pages_the_page_kind_listed_in_this_resync() -> None:
    fake = FakeNotion(paginated={"search": [[page()]], "comments": [[comment()]]})
    client = as_client(fake)
    await collect(PageExporter(client).get_resources(ListPageOptions()))
    await collect(CommentExporter(client).get_resources(ListCommentOptions()))
    assert [endpoint for endpoint, _ in fake.calls] == ["search", "comments"]
