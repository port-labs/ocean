from loguru import logger
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)

from gitlab.helpers.merge_request_comments import GITLAB_NOTEABLE_TYPE_MERGE_REQUEST
from gitlab.webhook.webhook_processors._merge_request_webhook_processor_base import (
    MergeRequestNoteWebhookRef,
    MergeRequestWebhookDispatchContext,
    _MergeRequestWebhookProcessorBase,
)


class MergeRequestCommentWebhookProcessor(_MergeRequestWebhookProcessorBase):
    events = ["note"]
    hooks = ["Note Hook"]

    async def should_process_event(self, event: WebhookEvent) -> bool:
        if not await super().should_process_event(event):
            return False
        noteable_type = event.payload.get("object_attributes", {}).get("noteable_type")
        return noteable_type == GITLAB_NOTEABLE_TYPE_MERGE_REQUEST

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        ref = MergeRequestNoteWebhookRef.from_payload(payload)
        if ref is None:
            logger.warning(
                "Skipping merge request note event; missing project id or merge request iid"
            )
            return WebhookEventRawResults(
                updated_raw_results=[], deleted_raw_results=[]
            )

        state = ref.merge_request_payload.get("state", "")
        logger.info(
            f"Handling merge request note webhook for project {ref.project_id} "
            f"merge request {ref.merge_request_iid} (state={state})"
        )

        return await self._dispatch_merge_request_webhook(
            resource_config,
            MergeRequestWebhookDispatchContext(
                project_id=ref.project_id,
                merge_request_iid=ref.merge_request_iid,
                state=state,
                updated_at_raw=ref.merge_request_payload.get("updated_at"),
                delete_payload=ref.merge_request_payload,
                require_review_discussion=True,
            ),
        )
