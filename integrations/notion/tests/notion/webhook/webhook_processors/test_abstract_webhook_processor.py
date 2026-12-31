import hashlib
import hmac
import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from port_ocean.core.handlers.webhook.webhook_event import WebhookEvent

from notion.webhook.webhook_processors.abstract_webhook_processor import (
    is_signature_valid,
    outside_selection,
    upserted_or_deleted,
)
from tests.payloads import PAGE_ID, event, page


def signed_event(
    payload: dict[str, Any], token: str | None, signature: str | None = None
) -> WebhookEvent:
    """A webhook event with the raw body Notion signed and its signature header."""
    body = json.dumps(payload, separators=(",", ":")).encode()
    headers: dict[str, str] = {}
    if signature is not None:
        headers["x-notion-signature"] = signature
    elif token is not None:
        digest = hmac.new(token.encode(), body, hashlib.sha256).hexdigest()
        headers["x-notion-signature"] = f"sha256={digest}"
    request = MagicMock()
    request.headers = headers
    request.body = AsyncMock(return_value=body)
    return WebhookEvent(
        trace_id="t", payload=payload, headers=headers, original_request=request
    )


PAYLOAD = event("page.properties_updated", PAGE_ID, "page")


async def test_valid_signature_is_accepted(webhook_token: str) -> None:
    assert await is_signature_valid(signed_event(PAYLOAD, webhook_token))


async def test_signature_with_another_token_is_rejected(webhook_token: str) -> None:
    assert not await is_signature_valid(signed_event(PAYLOAD, "attacker-token"))


async def test_tampered_body_is_rejected(webhook_token: str) -> None:
    good = signed_event(PAYLOAD, webhook_token)
    tampered = signed_event(
        {**PAYLOAD, "type": "page.deleted"},
        None,
        signature=good._original_request.headers["x-notion-signature"],  # type: ignore[union-attr]
    )
    assert not await is_signature_valid(tampered)


async def test_missing_signature_is_rejected(webhook_token: str) -> None:
    assert not await is_signature_valid(signed_event(PAYLOAD, None))


async def test_missing_original_request_is_rejected(webhook_token: str) -> None:
    assert not await is_signature_valid(
        WebhookEvent(trace_id="t", payload=PAYLOAD, headers={})
    )


async def test_without_a_configured_token_events_are_rejected() -> None:
    assert not await is_signature_valid(signed_event(PAYLOAD, None))
    assert not await is_signature_valid(signed_event(PAYLOAD, "any-token"))


def test_a_live_object_is_upserted() -> None:
    result = upserted_or_deleted(PAGE_ID, page(PAGE_ID))
    assert (result.updated_raw_results, result.deleted_raw_results) == (
        [page(PAGE_ID)],
        [],
    )


def test_a_trashed_or_missing_object_is_deleted() -> None:
    for item in ({**page(PAGE_ID), "in_trash": True}, {}):
        result = upserted_or_deleted(PAGE_ID, item)
        assert result.updated_raw_results == []
        assert result.deleted_raw_results == [{"id": PAGE_ID}]


def test_selection_compares_ids_in_any_form() -> None:
    parent_id = page(PAGE_ID)["parent"]["data_source_id"]
    dashless_upper = parent_id.replace("-", "").upper()
    assert not outside_selection(page(PAGE_ID), [dashless_upper])
    assert outside_selection(page(PAGE_ID), ["another-ds"])
