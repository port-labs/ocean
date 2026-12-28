from unittest.mock import MagicMock

from loguru import logger
from port_ocean.core.handlers.webhook.webhook_event import WebhookEvent

from notion.webhook.webhook_processors.verification_webhook_processor import (
    VerificationWebhookProcessor,
)
from tests.payloads import CHILD_PAGE_ID, event

VERIFY = {"verification_token": "fake-verification-token-for-tests"}


def _processor(payload: dict) -> VerificationWebhookProcessor:  # type: ignore[type-arg]
    return VerificationWebhookProcessor(
        WebhookEvent(trace_id="t", payload=payload, headers={})
    )


async def test_logs_the_token_and_syncs_nothing() -> None:
    messages: list[str] = []
    sink = logger.add(lambda message: messages.append(str(message)), level="WARNING")
    try:
        processor = _processor(VERIFY)
        assert await processor.should_process_event(processor.event)
    finally:
        logger.remove(sink)

    assert any(VERIFY["verification_token"] in m for m in messages)
    assert await processor.get_matching_kinds(processor.event) == []
    assert await processor.validate_payload(VERIFY)
    result = await processor.handle_event(VERIFY, MagicMock())
    assert result.updated_raw_results == [] and result.deleted_raw_results == []


async def test_ignores_regular_events() -> None:
    payload = event("page.created", CHILD_PAGE_ID, "page")
    processor = _processor(payload)
    assert not await processor.should_process_event(processor.event)


async def test_does_not_log_a_new_token_once_one_is_configured(
    webhook_token: str,
) -> None:
    messages: list[str] = []
    sink = logger.add(lambda message: messages.append(str(message)), level="WARNING")
    try:
        processor = _processor(VERIFY)
        assert await processor.should_process_event(processor.event)
    finally:
        logger.remove(sink)
    assert messages
    assert not any(VERIFY["verification_token"] in m for m in messages)
