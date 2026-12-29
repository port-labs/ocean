from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)

from notion.clients.client_factory import create_notion_client
from notion.clients.models import NotionDatabase, NotionObject
from notion.core.exporters.data_source import (
    DataSourceExporter,
    SingleDataSourceOptions,
)
from notion.core.exporters.data_source.live_events import (
    DATA_SOURCE_EVENTS,
    DATABASE_WITH_DATA_SOURCES_EVENTS,
)
from notion.core.exporters.database import DatabaseExporter, SingleDatabaseOptions
from notion.kinds import ObjectKind
from notion.webhook.models import NotionWebhookEvent
from notion.webhook.webhook_processors.abstract_webhook_processor import (
    NotionAbstractWebhookProcessor,
    upserted_or_deleted,
)


class DataSourceWebhookProcessor(NotionAbstractWebhookProcessor):
    events = DATA_SOURCE_EVENTS | DATABASE_WITH_DATA_SOURCES_EVENTS

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        return [ObjectKind.DATA_SOURCE]

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        event = NotionWebhookEvent.model_validate(payload)
        client = create_notion_client()
        exporter = DataSourceExporter(client)
        if event.type in DATABASE_WITH_DATA_SOURCES_EVENTS:
            database = await DatabaseExporter(client).get_resource(
                SingleDatabaseOptions(database_id=event.entity.id)
            )
            data_sources = []
            for ref in NotionDatabase.model_validate(database).data_sources:
                data_source = await exporter.get_resource(
                    SingleDataSourceOptions(data_source_id=ref.id)
                )
                if data_source and NotionObject.of(data_source).is_live("data_source"):
                    data_sources.append(data_source)
            return WebhookEventRawResults(
                updated_raw_results=data_sources, deleted_raw_results=[]
            )

        data_source_id = event.entity.id
        data_source = await exporter.get_resource(
            SingleDataSourceOptions(data_source_id=data_source_id)
        )
        return upserted_or_deleted(data_source_id, data_source)
