from loguru import logger
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)

from notion.core.exporters.comment.live_events import COMMENT_EVENTS
from notion.core.exporters.data_source.live_events import DATA_SOURCE_EVENTS
from notion.core.exporters.database.live_events import (
    DATA_SOURCE_LIFECYCLE_EVENTS,
    DATABASE_EVENTS,
)
from notion.core.exporters.page.live_events import PAGE_EVENTS
from notion.webhook.webhook_processors.abstract_webhook_processor import (
    NotionAbstractWebhookProcessor,
    is_signature_valid,
)

SYNCED_EVENTS = (
    PAGE_EVENTS
    | DATABASE_EVENTS
    | DATA_SOURCE_LIFECYCLE_EVENTS
    | DATA_SOURCE_EVENTS
    | COMMENT_EVENTS
)


class IgnoredEventsWebhookProcessor(NotionAbstractWebhookProcessor):
    """Acknowledges Notion events no kind syncs, such as ``view.*`` and
    ``file_upload.*``, or event types Notion adds later.

    Without it Ocean answers them with an error and Notion keeps retrying.
    """

    def _handles(self, payload: EventPayload) -> bool:
        event_type = payload.get("type")
        return isinstance(event_type, str) and event_type not in SYNCED_EVENTS

    async def should_process_event(self, event: WebhookEvent) -> bool:
        if not self._handles(event.payload) or not await is_signature_valid(event):
            return False
        logger.info(f"Ignoring Notion event {event.payload['type']}: no kind syncs it")
        return True

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        return []

    async def validate_payload(self, payload: EventPayload) -> bool:
        return self._handles(payload)

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        return WebhookEventRawResults(updated_raw_results=[], deleted_raw_results=[])
