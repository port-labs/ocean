import hashlib
import hmac
from typing import Any, ClassVar

from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.webhook.abstract_webhook_processor import (
    AbstractWebhookProcessor,
)
from port_ocean.core.handlers.webhook.webhook_event import (
    EventHeaders,
    EventPayload,
    WebhookEvent,
)

SIGNATURE_HEADER = "x-jfrog-event-auth"


class JFrogAbstractWebhookProcessor(AbstractWebhookProcessor):
    """Base for JFrog Event Service deliveries.

    A delivery looks like ``{"domain": "docker", "event_type": "pushed",
    "data": {...}, "subscription_key": ..., "jpd_origin": ...}``. When the
    subscription has a secret, ``X-JFrog-Event-Auth`` is the hex
    HMAC-SHA256 of the raw body.

    Processors re-read the changed resource from JFrog instead of mapping the
    payload, so live events and resyncs produce the same entities.
    """

    domain: ClassVar[str]
    event_types: ClassVar[set[str]]

    async def should_process_event(self, event: WebhookEvent) -> bool:
        payload = event.payload
        return (
            payload.get("domain") == self.domain
            and payload.get("event_type") in self.event_types
        )

    async def authenticate(self, payload: EventPayload, headers: EventHeaders) -> bool:
        secret = ocean.integration_config.get("webhook_secret")
        if not secret:
            return True
        signature = headers.get(SIGNATURE_HEADER, "")
        request = self.event._original_request
        if not signature or request is None:
            logger.warning("Rejected a JFrog event without a signature")
            return False
        expected = hmac.new(
            secret.encode(), await request.body(), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(signature, expected):
            logger.warning("Rejected a JFrog event with an invalid signature")
            return False
        return True

    async def validate_payload(self, payload: EventPayload) -> bool:
        return isinstance(payload.get("data"), dict)

    @staticmethod
    def data(payload: EventPayload) -> dict[str, Any]:
        return payload["data"]
