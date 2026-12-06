from loguru import logger
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)

from gitlab.webhook.webhook_processors._merge_request_webhook_processor_base import (
    MergeRequestWebhookDispatchContext,
    _MergeRequestWebhookProcessorBase,
)


class MergeRequestWebhookProcessor(_MergeRequestWebhookProcessorBase):
    events = ["merge_request"]
    hooks = ["Merge Request Hook"]

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:

        object_attrs = payload["object_attributes"]

        merge_request_id = object_attrs["iid"]
        project_id = payload["project"]["id"]
        state = object_attrs["state"]

        logger.info(
            f"Handling merge request webhook event for project {project_id} and merge request {merge_request_id} with state {state}"
        )

        result = await self._dispatch_merge_request_webhook(
            resource_config,
            MergeRequestWebhookDispatchContext(
                project_id=project_id,
                merge_request_iid=merge_request_id,
                state=state,
                updated_at_raw=object_attrs.get("updated_at"),
                delete_payload=object_attrs,
            ),
        )

        if result.updated_raw_results:
            logger.info(
                f"Successfully created result for merge request {merge_request_id} in {state} state"
            )

        return result