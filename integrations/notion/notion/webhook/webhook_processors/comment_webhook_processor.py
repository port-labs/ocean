from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)

from notion.clients.client_factory import create_notion_client
from notion.config.selectors import NotionCommentSelector
from notion.core.exporters.comment import CommentExporter, SingleCommentOptions
from notion.core.exporters.comment.live_events import COMMENT_EVENTS
from notion.core.exporters.page import PageExporter, SinglePageOptions
from notion.kinds import ObjectKind
from notion.webhook.models import NotionWebhookEvent
from notion.webhook.webhook_processors.abstract_webhook_processor import (
    NotionAbstractWebhookProcessor,
    deleted,
    outside_selection,
    selected_data_source_ids,
    upserted_or_deleted,
)


class CommentWebhookProcessor(NotionAbstractWebhookProcessor):
    events = COMMENT_EVENTS

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        return [ObjectKind.COMMENT]

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        comment_id = NotionWebhookEvent.model_validate(payload).entity.id
        client = create_notion_client()
        comment = await CommentExporter(client).get_resource(
            SingleCommentOptions(
                comment_id=comment_id,
                include_inline=_includes_inline(resource_config),
            )
        )
        data_source_ids = selected_data_source_ids(resource_config)
        if comment and data_source_ids:
            page = await PageExporter(client).get_resource(
                SinglePageOptions(page_id=comment["__page_id"])
            )
            if outside_selection(page, data_source_ids):
                return deleted(comment_id)
        return upserted_or_deleted(comment_id, comment)


def _includes_inline(resource_config: ResourceConfig) -> bool:
    selector = resource_config.selector
    return isinstance(selector, NotionCommentSelector) and (
        selector.include_inline_comments
    )
