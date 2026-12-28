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


async def test_get_one_takes_the_page_from_the_comment_itself() -> None:
    fake = FakeNotion(single={f"comments/{COMMENT_ID}": comment()})
    exporter = CommentExporter(as_client(fake))
    fetched = await exporter.get_resource(SingleCommentOptions(comment_id=COMMENT_ID))
    assert fetched["__page_id"] == CHILD_PAGE_ID


def _inline(comment_id: str = "inline-1") -> dict:  # type: ignore[type-arg]
    return {
        **comment(comment_id),
        "parent": {"type": "block_id", "block_id": "a-paragraph-block"},
    }


async def test_inline_block_comments_are_not_synced() -> None:
    fake = FakeNotion(
        single={"comments/inline-1": _inline()},
        paginated={"search": [[page()]], "comments": [[comment(), _inline()]]},
    )
    exporter = CommentExporter(as_client(fake))
    assert (
        await exporter.get_resource(SingleCommentOptions(comment_id="inline-1")) == {}
    )
    batches = await collect(exporter.get_resources(ListCommentOptions()))
    assert [c["id"] for batch in batches for c in batch] == [COMMENT_ID]


async def test_get_one_missing_comment_is_empty() -> None:
    exporter = CommentExporter(as_client(FakeNotion()))
    assert await exporter.get_resource(SingleCommentOptions(comment_id="gone")) == {}


async def test_reuses_the_pages_the_page_kind_listed_in_this_resync() -> None:
    fake = FakeNotion(paginated={"search": [[page()]], "comments": [[comment()]]})
    client = as_client(fake)
    await collect(PageExporter(client).get_resources(ListPageOptions()))
    await collect(CommentExporter(client).get_resources(ListCommentOptions()))
    assert [endpoint for endpoint, _ in fake.calls] == ["search", "comments"]
