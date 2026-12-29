from notion.webhook.models import NotionWebhookEvent
from tests.payloads import COMMENT_ID, DATABASE_ID, PAGE_ID, event


def test_parses_the_keys_processors_read() -> None:
    parsed = NotionWebhookEvent.safe_parse(
        event("comment.created", COMMENT_ID, "comment", page_id=PAGE_ID)
    )
    assert parsed is not None
    assert (parsed.type, parsed.entity.id, parsed.data.page_id) == (
        "comment.created",
        COMMENT_ID,
        PAGE_ID,
    )


def test_reads_the_parent_of_data_source_events() -> None:
    payload = event(
        "data_source.created",
        "ds",
        "data_source",
        parent={"id": DATABASE_ID, "type": "database"},
    )
    parsed = NotionWebhookEvent.safe_parse(payload)
    assert parsed is not None and parsed.data.parent is not None
    assert (parsed.data.parent.id, parsed.data.parent.type) == (
        DATABASE_ID,
        "database",
    )


def test_missing_or_null_data_is_empty() -> None:
    payload = {"type": "page.created", "entity": {"id": PAGE_ID}, "data": None}
    parsed = NotionWebhookEvent.safe_parse(payload)
    assert parsed is not None and parsed.data.page_id is None
    del payload["data"]
    assert NotionWebhookEvent.safe_parse(payload) is not None


def test_payloads_without_an_entity_id_are_rejected() -> None:
    for payload in (
        {"type": "page.created"},
        {"type": "page.created", "entity": "not-an-object"},
        {"type": "page.created", "entity": {"id": ""}},
        {"entity": {"id": PAGE_ID}},
    ):
        assert NotionWebhookEvent.safe_parse(payload) is None
