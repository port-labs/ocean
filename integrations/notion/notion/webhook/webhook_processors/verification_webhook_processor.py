from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.abstract_webhook_processor import (
    AbstractWebhookProcessor,
)
from port_ocean.core.handlers.webhook.webhook_event import (
    EventHeaders,
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)


class VerificationWebhookProcessor(AbstractWebhookProcessor):
    """Surfaces the one-time ``verification_token`` Notion sends a new subscription.

    Notion shows no token in its UI: you read it from the endpoint and paste it
    back to verify the subscription. The same token signs every later event, so
    also set it as ``notionWebhookVerificationToken``.

    The token is the signing secret, so it's logged only while no token is
    configured, during setup. Once one is set, a new token isn't logged.
    """

    async def should_process_event(self, event: WebhookEvent) -> bool:
        token = event.payload.get("verification_token")
        if not token:
            return False
        if ocean.integration_config.get("notion_webhook_verification_token"):
            logger.warning(
                "Notion sent a new webhook verification token, which wasn't "
                "logged because notionWebhookVerificationToken is already set. "
                "If you recreated the subscription, clear that setting and use "
                "Resend token in Notion to read the new one."
            )
            return True
        logger.warning(
            "Notion sent a webhook verification token. Paste it in the "
            "subscription's Verify dialog in your Notion connection settings, and "
            "set it as the integration's notionWebhookVerificationToken to verify "
            f"event signatures: {token}"
        )
        return True

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        # Nothing to sync: the token is the whole point of this request.
        return []

    async def authenticate(self, payload: EventPayload, headers: EventHeaders) -> bool:
        return True

    async def validate_payload(self, payload: EventPayload) -> bool:
        return "verification_token" in payload

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        return WebhookEventRawResults(updated_raw_results=[], deleted_raw_results=[])
