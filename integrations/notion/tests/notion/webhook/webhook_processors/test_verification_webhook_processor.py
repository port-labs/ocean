from unittest.mock import AsyncMock, MagicMock, patch


from loguru import logger
from port_ocean.context.ocean import ocean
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


def _capture_logs() -> tuple[list[str], int]:
    messages: list[str] = []
    return messages, logger.add(
        lambda message: messages.append(str(message)), level="WARNING"
    )


async def test_self_hosted_keeps_the_token_for_signature_checks() -> None:
    from notion.webhook.verification_token import current_verification_token
    from notion.webhook.webhook_processors.abstract_webhook_processor import (
        is_signature_valid,
    )
    from tests.notion.webhook.webhook_processors.test_abstract_webhook_processor import (
        PAYLOAD,
        signed_event,
    )

    processor = _processor(VERIFY)
    assert await processor.should_process_event(processor.event)
    assert current_verification_token() == VERIFY["verification_token"]
    # Events Notion signs with that token now pass without any manual setting.
    assert await is_signature_valid(signed_event(PAYLOAD, VERIFY["verification_token"]))
    assert not await is_signature_valid(signed_event(PAYLOAD, "attacker-token"))


async def test_hosted_stores_the_token_as_an_org_secret() -> None:
    port_client = MagicMock()
    port_client.upsert_organization_secret = AsyncMock()
    port_client.patch_integration = AsyncMock()
    with (
        patch.object(ocean.app, "is_saas", return_value=True),
        patch.object(ocean.app, "port_client", port_client),
    ):
        ocean.app.config.integration.identifier = "my-notion"
        ocean.app.config.integration.type = "notion"
        messages, sink = _capture_logs()
        try:
            processor = _processor(VERIFY)
            assert await processor.should_process_event(processor.event)
        finally:
            logger.remove(sink)

    name = "_MY_NOTION_NOTION_WEBHOOK_VERIFICATION_TOKEN"
    kwargs = port_client.upsert_organization_secret.await_args.kwargs
    assert kwargs["secret_name"] == name
    assert kwargs["secret_value"] == VERIFY["verification_token"]
    port_client.patch_integration.assert_awaited_once_with(
        spec={"integrationSpec": {"notionWebhookVerificationToken": name}}
    )
    assert any(name in m for m in messages)


async def test_a_second_token_is_neither_logged_nor_adopted() -> None:
    from notion.webhook.verification_token import current_verification_token

    first = _processor(VERIFY)
    assert await first.should_process_event(first.event)
    forged = {"verification_token": "forged-token"}
    messages, sink = _capture_logs()
    try:
        processor = _processor(forged)
        assert await processor.should_process_event(processor.event)
    finally:
        logger.remove(sink)
    assert current_verification_token() == VERIFY["verification_token"]
    assert not any("forged-token" in m for m in messages)


async def test_store_failure_keeps_the_token_in_memory() -> None:
    import httpx

    from notion.webhook.verification_token import (
        capture_verification_token,
        current_verification_token,
    )

    port_client = MagicMock()
    port_client.upsert_organization_secret = AsyncMock(
        side_effect=httpx.ConnectError("down")
    )
    with (
        patch.object(ocean.app, "is_saas", return_value=True),
        patch.object(ocean.app, "port_client", port_client),
    ):
        assert await capture_verification_token("tok") is None
    assert current_verification_token() == "tok"


async def test_oauth_installation_never_takes_a_handshake_token() -> None:
    from notion.webhook.verification_token import current_verification_token

    messages, sink = _capture_logs()
    try:
        with patch.object(
            ocean.app.config, "oauth_access_token_file_path", "/tmp/token"
        ):
            processor = _processor(VERIFY)
            assert await processor.should_process_event(processor.event)
    finally:
        logger.remove(sink)
    assert current_verification_token() is None
    assert not any(VERIFY["verification_token"] in m for m in messages)
