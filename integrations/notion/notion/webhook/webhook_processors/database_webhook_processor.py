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
from notion.webhook.webhook_processors.abstract_webhook_processor import (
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
        if payload["type"] in DATABASE_EVENTS:
            return True
        parent = (payload.get("data") or {}).get("parent")
        return (
            isinstance(parent, dict)
            and parent.get("type") == "database"
            and bool(parent.get("id"))
        )

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        if payload["type"] in DATABASE_EVENTS:
            database_id = payload["entity"]["id"]
        else:
            database_id = payload["data"]["parent"]["id"]
        database = await DatabaseExporter(create_notion_client()).get_resource(
            SingleDatabaseOptions(database_id=database_id)
        )
        return upserted_or_deleted(database_id, database)
