from loguru import logger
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
    """

    async def should_process_event(self, event: WebhookEvent) -> bool:
        token = event.payload.get("verification_token")
        if not token:
            return False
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
