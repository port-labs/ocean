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


async def test_the_token_notion_signs_with_is_adopted() -> None:
    from notion.webhook.verification_token import current_verification_token
    from notion.webhook.webhook_processors.abstract_webhook_processor import (
        is_signature_valid,
    )
    from tests.notion.webhook.webhook_processors.test_abstract_webhook_processor import (
        PAYLOAD,
        signed_event,
    )

    forged = {"verification_token": "forged-token"}
    messages, sink = _capture_logs()
    try:
        for payload in (forged, VERIFY):
            processor = _processor(payload)
            assert await processor.should_process_event(processor.event)
    finally:
        logger.remove(sink)
    # Both are logged: a forged request can't hide Notion's token.
    assert any("forged-token" in m for m in messages)
    assert any(VERIFY["verification_token"] in m for m in messages)
    assert current_verification_token() is None

    assert await is_signature_valid(signed_event(PAYLOAD, VERIFY["verification_token"]))
    assert current_verification_token() == VERIFY["verification_token"]
    # The forged candidate is dropped once Notion's token is known.
    assert not await is_signature_valid(signed_event(PAYLOAD, "forged-token"))


async def test_hosted_stores_the_adopted_token_as_an_org_secret() -> None:
    from notion.webhook.webhook_processors.abstract_webhook_processor import (
        is_signature_valid,
    )
    from tests.notion.webhook.webhook_processors.test_abstract_webhook_processor import (
        PAYLOAD,
        signed_event,
    )

    port_client = MagicMock()
    port_client.upsert_organization_secret = AsyncMock()
    port_client.patch_integration = AsyncMock()
    with (
        patch.object(ocean.app, "is_saas", return_value=True),
        patch.object(ocean.app, "port_client", port_client),
    ):
        ocean.app.config.integration.identifier = "my-notion"
        ocean.app.config.integration.type = "notion"
        processor = _processor(VERIFY)
        assert await processor.should_process_event(processor.event)
        port_client.upsert_organization_secret.assert_not_awaited()
        messages, sink = _capture_logs()
        try:
            assert await is_signature_valid(
                signed_event(PAYLOAD, VERIFY["verification_token"])
            )
        finally:
            logger.remove(sink)

    name = "_MY_NOTION_NOTION_WEBHOOK_VERIFICATION_TOKEN"
    kwargs = port_client.upsert_organization_secret.await_args.kwargs
    assert kwargs["secret_name"] == name
    assert kwargs["secret_value"] == VERIFY["verification_token"]
    port_client.patch_integration.assert_awaited_once_with(
        spec={"integrationSpec": {"notionWebhookVerificationToken": name}}
    )
    assert not any(VERIFY["verification_token"] in m for m in messages)


async def test_only_the_newest_candidates_are_kept() -> None:
    from notion.webhook.verification_token import MAX_CANDIDATES, candidates

    for n in range(MAX_CANDIDATES + 5):
        processor = _processor({"verification_token": f"tok-{n}"})
        assert await processor.should_process_event(processor.event)
    kept = candidates()
    assert len(kept) == MAX_CANDIDATES
    assert kept[0] == f"tok-{MAX_CANDIDATES + 4}"


async def test_store_failure_keeps_the_token_in_memory() -> None:
    import httpx

    from notion.webhook.verification_token import (
        adopt_verification_token,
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
        assert await adopt_verification_token("tok") is None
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
