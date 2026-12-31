from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)

from notion.clients.client_factory import create_notion_client
from notion.core.exporters.page import PageExporter, SinglePageOptions
from notion.core.exporters.page.live_events import PAGE_EVENTS
from notion.kinds import ObjectKind
from notion.webhook.models import NotionWebhookEvent
from notion.webhook.webhook_processors.abstract_webhook_processor import (
    NotionAbstractWebhookProcessor,
    deleted,
    outside_selection,
    selected_data_source_ids,
    upserted_or_deleted,
)


class PageWebhookProcessor(NotionAbstractWebhookProcessor):
    events = PAGE_EVENTS

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        return [ObjectKind.PAGE]

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        # Even page.deleted is re-fetched: a delete undone within the minute
        # Notion aggregates over leaves the page live, and an unsigned event
        # can't remove a page that still exists.
        page_id = NotionWebhookEvent.model_validate(payload).entity.id
        page = await PageExporter(create_notion_client()).get_resource(
            SinglePageOptions(page_id=page_id)
        )
        if outside_selection(page, selected_data_source_ids(resource_config)):
            # Not in this resource's data sources (or moved out of them).
            return deleted(page_id)
        return upserted_or_deleted(page_id, page)
