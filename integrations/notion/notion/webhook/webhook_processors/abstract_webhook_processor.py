import hashlib
import hmac
from abc import abstractmethod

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
from port_ocean.core.ocean_types import RAW_ITEM

from notion.clients.models import NotionObject
from notion.config.selectors import DataSourceScopedSelector
from notion.helpers.constants import SIGNATURE_HEADER, SIGNATURE_PREFIX
from notion.helpers.ids import normalize_id
from notion.webhook.models import NotionWebhookEvent
from notion.webhook.verification_token import (
    adopt_verification_token,
    candidates,
    current_verification_token,
)


async def is_signature_valid(event: WebhookEvent) -> bool:
    """Check ``X-Notion-Signature``: HMAC-SHA256 of the raw body, keyed by the
    subscription's verification token.

    During setup, before a token is in use, the first event that verifies with
    one of the logged candidate tokens adopts it. Without any token, events are
    rejected.
    """
    token = current_verification_token()
    pending = [] if token else candidates()
    if not token and not pending:
        logger.warning(
            "Ignored a Notion webhook event: set notionWebhookVerificationToken "
            "to the subscription's verification token to receive live events"
        )
        return False
    request = event._original_request
    if request is None:
        logger.error("Notion webhook event has no original request to verify")
        return False
    signature = request.headers.get(SIGNATURE_HEADER)
    if not signature:
        logger.warning("Rejected a Notion webhook without X-Notion-Signature")
        return False
    body = await request.body()
    if token:
        if _signed_with(token, body, signature):
            return True
    else:
        for candidate in pending:
            if _signed_with(candidate, body, signature):
                stored_as = await adopt_verification_token(candidate)
                logger.info(
                    "Verified the first signed Notion event and started using its "
                    "verification token"
                    + (
                        f", stored as the organization secret '{stored_as}'"
                        if stored_as
                        else ""
                    )
                )
                return True
    logger.warning("Rejected a Notion webhook with an invalid signature")
    return False


def _signed_with(token: str, body: bytes, signature: str) -> bool:
    digest = hmac.new(token.encode(), body, hashlib.sha256)
    return hmac.compare_digest(signature, SIGNATURE_PREFIX + digest.hexdigest())


def is_from_this_workspace(event: WebhookEvent) -> bool:
    """Whether a signed event belongs to the installed workspace.

    Port's Notion OAuth app sends every workspace's events to one receiver,
    which forwards each to the matching installations. This check is the
    installation's own guard against a misrouted event.
    """
    workspace_id = ocean.integration_config.get("notion_workspace_id")
    if not workspace_id:
        return True
    if normalize_id(str(event.payload.get("workspace_id", ""))) == normalize_id(
        workspace_id
    ):
        return True
    logger.warning("Ignored a Notion webhook event from another workspace")
    return False


def deleted(entity_id: str) -> WebhookEventRawResults:
    return WebhookEventRawResults(
        updated_raw_results=[], deleted_raw_results=[{"id": entity_id}]
    )


def upserted_or_deleted(entity_id: str, item: RAW_ITEM) -> WebhookEventRawResults:
    """A re-fetched object: gone (404) or trashed means delete, else upsert."""
    if not item or NotionObject.of(item).in_trash:
        return deleted(entity_id)
    return WebhookEventRawResults(updated_raw_results=[item], deleted_raw_results=[])


class NotionAbstractWebhookProcessor(AbstractWebhookProcessor):
    """Routes Notion events by ``type`` and verifies their signature.

    The signature needs the raw body, which ``authenticate`` doesn't receive,
    so it's checked in ``should_process_event``.
    """

    events: frozenset[str] = frozenset()

    async def authenticate(self, payload: EventPayload, headers: EventHeaders) -> bool:
        return True

    async def should_process_event(self, event: WebhookEvent) -> bool:
        if not self._handles(event.payload):
            return False
        return await is_signature_valid(event) and is_from_this_workspace(event)

    def _handles(self, payload: EventPayload) -> bool:
        return payload.get("type") in self.events

    async def validate_payload(self, payload: EventPayload) -> bool:
        event = NotionWebhookEvent.safe_parse(payload)
        return event is not None and event.type in self.events

    @abstractmethod
    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults: ...


NOTHING = WebhookEventRawResults(updated_raw_results=[], deleted_raw_results=[])


def selected_data_source_ids(resource_config: ResourceConfig) -> list[str]:
    """The ``dataSourceIds`` a resource narrows to; empty means every page."""
    selector = resource_config.selector
    if isinstance(selector, DataSourceScopedSelector):
        return selector.data_source_ids
    return []


def outside_selection(page: RAW_ITEM, data_source_ids: list[str]) -> bool:
    """Whether a live page belongs to none of the selected data sources.

    The resync only lists the selected data sources' pages, so a resource that
    narrows with ``dataSourceIds`` must not gain other pages from live events,
    and must drop a page that moved out of them.
    """
    if not data_source_ids or not page:
        return False
    parent_id = NotionObject.of(page).parent.data_source_id
    return not parent_id or normalize_id(parent_id) not in set(
        map(normalize_id, data_source_ids)
    )
