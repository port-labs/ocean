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


async def test_inline_comments_are_not_synced_by_default() -> None:
    fake = FakeNotion(
        single={"comments/inline-1": _inline()},
        paginated={"search": [[page()]], "comments": [[comment()]]},
    )
    exporter = CommentExporter(as_client(fake))
    assert (
        await exporter.get_resource(SingleCommentOptions(comment_id="inline-1")) == {}
    )
    batches = await collect(exporter.get_resources(ListCommentOptions()))
    assert [c["id"] for batch in batches for c in batch] == [COMMENT_ID]
    # Without inline comments, no page's blocks are read.
    assert not any(endpoint.startswith("blocks/") for endpoint, _ in fake.calls)


async def test_get_one_missing_comment_is_empty() -> None:
    exporter = CommentExporter(as_client(FakeNotion()))
    assert await exporter.get_resource(SingleCommentOptions(comment_id="gone")) == {}


async def test_reuses_the_pages_the_page_kind_listed_in_this_resync() -> None:
    fake = FakeNotion(paginated={"search": [[page()]], "comments": [[comment()]]})
    client = as_client(fake)
    await collect(PageExporter(client).get_resources(ListPageOptions()))
    await collect(CommentExporter(client).get_resources(ListCommentOptions()))
    assert [endpoint for endpoint, _ in fake.calls] == ["search", "comments"]


def _block(block_id: str, has_children: bool = False, kind: str = "paragraph") -> dict:  # type: ignore[type-arg]
    return {
        "object": "block",
        "id": block_id,
        "type": kind,
        "has_children": has_children,
    }


async def test_inline_comments_walk_every_block_of_the_page() -> None:
    fake = FakeNotion(
        paginated={
            "search": [[page()]],
            f"comments?block_id={CHILD_PAGE_ID}": [[comment()]],
            f"blocks/{CHILD_PAGE_ID}/children": [
                [
                    _block("a-paragraph-block"),
                    _block("a-toggle", has_children=True),
                    _block("a-sub-page", has_children=True, kind="child_page"),
                ]
            ],
            "blocks/a-toggle/children": [[_block("nested-block")]],
            "comments?block_id=a-paragraph-block": [[_inline("inline-1")]],
            "comments?block_id=nested-block": [[_inline("inline-2")]],
        }
    )
    batches = await collect(
        CommentExporter(as_client(fake)).get_resources(
            ListCommentOptions(include_inline=True)
        )
    )
    synced = [c for batch in batches for c in batch]
    assert [c["id"] for c in synced] == [COMMENT_ID, "inline-1", "inline-2"]
    assert {c["__page_id"] for c in synced} == {CHILD_PAGE_ID}
    walked = [e for e, _ in fake.calls if e.startswith("blocks/")]
    # A sub-page is a page of its own: its blocks aren't this page's content.
    assert "blocks/a-sub-page/children" not in walked
    assert all(
        kwargs["capability"] == "Read content"
        for endpoint, kwargs in fake.calls
        if endpoint.startswith("blocks/")
    )


async def test_get_one_inline_comment_follows_its_blocks_up_to_the_page() -> None:
    fake = FakeNotion(
        single={
            "comments/inline-1": _inline(),
            "blocks/a-paragraph-block": {
                **_block("a-paragraph-block"),
                "parent": {"type": "block_id", "block_id": "a-toggle"},
            },
            "blocks/a-toggle": {
                **_block("a-toggle", has_children=True),
                "parent": {"type": "page_id", "page_id": PAGE_ID},
            },
        }
    )
    fetched = await CommentExporter(as_client(fake)).get_resource(
        SingleCommentOptions(comment_id="inline-1", include_inline=True)
    )
    assert fetched["id"] == "inline-1"
    assert fetched["__page_id"] == PAGE_ID


async def test_get_one_inline_comment_with_no_page_is_empty() -> None:
    fake = FakeNotion(single={"comments/inline-1": _inline()})
    fetched = await CommentExporter(as_client(fake)).get_resource(
        SingleCommentOptions(comment_id="inline-1", include_inline=True)
    )
    assert fetched == {}
