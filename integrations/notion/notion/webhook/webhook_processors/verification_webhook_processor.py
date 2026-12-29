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

from notion.webhook.verification_token import (
    capture_verification_token,
    current_verification_token,
)


class VerificationWebhookProcessor(AbstractWebhookProcessor):
    """Handles the one-time ``verification_token`` Notion sends a new subscription.

    Notion shows no token in its UI: someone reads it from the endpoint and
    pastes it into the subscription's Verify dialog. The same token signs every
    later event. The first token is kept for signature checks and, on Port's
    hosted runtime, stored as an organization secret that
    ``notionWebhookVerificationToken`` points at.

    It's written to the log only during setup, while no token is known, since
    someone has to paste it into Notion. A later token is neither logged nor
    adopted, so a forged verification request can't replace the real one.
    """

    async def should_process_event(self, event: WebhookEvent) -> bool:
        token = event.payload.get("verification_token")
        if not token:
            return False
        if is_oauth_installation():
            # Port's Notion app is verified once, at Port's shared receiver.
            # A handshake here isn't from Notion's flow, so it's never trusted.
            logger.warning(
                "Ignored a Notion webhook verification request: this installation "
                "uses Port's Notion OAuth app, whose events Port forwards signed"
            )
            return True
        if current_verification_token():
            logger.warning(
                "Notion sent a new webhook verification token. It wasn't logged or "
                "used, because the integration already has one. If you recreated "
                "the subscription, clear notionWebhookVerificationToken and use "
                "Resend token in Notion."
            )
            return True
        stored_as = await capture_verification_token(token)
        where = (
            f"It's stored as the Port organization secret '{stored_as}' and set "
            "as the integration's notionWebhookVerificationToken"
            if stored_as
            else "Also set it as the integration's notionWebhookVerificationToken "
            "so it survives a restart"
        )
        logger.warning(
            "Notion sent a webhook verification token. Paste it into the "
            "subscription's Verify dialog in your Notion connection settings. "
            f"{where}. Token: {token}"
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


def is_oauth_installation() -> bool:
    return ocean.app.config.oauth_access_token_file_path is not None
