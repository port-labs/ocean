from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)

from notion.clients.client_factory import create_notion_client
from notion.core.exporters.database import DatabaseExporter, SingleDatabaseOptions
from notion.core.exporters.database.live_events import (
    DATA_SOURCE_LIFECYCLE_EVENTS,
    DATABASE_EVENTS,
)
from notion.kinds import ObjectKind
from notion.webhook.models import NotionWebhookEvent
from notion.webhook.webhook_processors.abstract_webhook_processor import (
    NOTHING,
    NotionAbstractWebhookProcessor,
    upserted_or_deleted,
)


class DatabaseWebhookProcessor(NotionAbstractWebhookProcessor):
    """Database events, plus data source lifecycle events, which change the
    parent database's list of data sources."""

    events = DATABASE_EVENTS | DATA_SOURCE_LIFECYCLE_EVENTS

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        return [ObjectKind.DATABASE]

    async def validate_payload(self, payload: EventPayload) -> bool:
        if not await super().validate_payload(payload):
            return False
        event = NotionWebhookEvent.model_validate(payload)
        if event.type in DATABASE_EVENTS:
            return True
        # A data source's parent is always a database. Notion's examples omit
        # ``type``, so only a parent that names another type is skipped.
        parent = event.data.parent
        return (
            parent is not None and bool(parent.id) and parent.type in (None, "database")
        )

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        event = NotionWebhookEvent.model_validate(payload)
        if event.type in DATABASE_EVENTS:
            database_id = event.entity.id
        elif event.data.parent and event.data.parent.id:
            database_id = event.data.parent.id
        else:
            return NOTHING
        database = await DatabaseExporter(create_notion_client()).get_resource(
            SingleDatabaseOptions(database_id=database_id)
        )
        return upserted_or_deleted(database_id, database)
