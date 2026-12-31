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
    add_candidate,
    current_verification_token,
)


class VerificationWebhookProcessor(AbstractWebhookProcessor):
    """Handles the one-time ``verification_token`` Notion sends a new subscription.

    Notion shows no token in its UI: someone reads it from the log and pastes it
    into the subscription's Verify dialog. Anyone can send this request, so each
    token is only a candidate until an event signed with it arrives (see
    ``verification_token``). Tokens are logged only during setup, while no token
    is in use, since someone has to paste the real one into Notion.
    """

    async def should_process_event(self, event: WebhookEvent) -> bool:
        token = event.payload.get("verification_token")
        if not token:
            return False
        if current_verification_token():
            logger.warning(
                "Notion sent a new webhook verification token. It wasn't logged or "
                "used, because the integration already has one. If you recreated "
                "the subscription, clear notionWebhookVerificationToken and use "
                "Resend token in Notion."
            )
            return True
        add_candidate(token)
        logger.warning(
            "Received a Notion webhook verification token. Paste it into the "
            "subscription's Verify dialog in your Notion connection settings. "
            "Anyone can send this request, so if several tokens were logged, try "
            "the newest first: Notion accepts only its own. The integration starts "
            "using the token with the first event Notion signs with it"
            + (
                ", and stores it as a Port organization secret."
                if ocean.app.is_saas()
                else "; also set it as notionWebhookVerificationToken so it "
                "survives a restart."
            )
            + f" Token: {token}"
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
