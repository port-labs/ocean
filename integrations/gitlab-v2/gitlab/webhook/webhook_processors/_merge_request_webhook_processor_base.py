from dataclasses import dataclass
from typing import Any, cast

from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)

from gitlab.helpers.utils import ObjectKind
from gitlab.webhook.merge_request_webhook_shared import (
    handle_merge_request_webhook_event,
)
from gitlab.webhook.webhook_processors._gitlab_abstract_webhook_processor import (
    _GitlabAbstractWebhookProcessor,
)
from integration import GitlabMergeRequestResourceConfig


@dataclass(frozen=True)
class MergeRequestWebhookDispatchContext:
    project_id: Any
    merge_request_iid: Any
    state: str
    updated_at_raw: str | None
    delete_payload: dict[str, Any]
    require_review_discussion: bool = False


def parse_note_webhook_project_and_mr_iid(
    payload: EventPayload,
) -> tuple[Any, Any, dict[str, Any]] | None:
    merge_request_payload = payload.get("merge_request")
    project = payload.get("project")
    if not isinstance(merge_request_payload, dict) or not isinstance(project, dict):
        return None

    project_id = project.get("id")
    merge_request_iid = merge_request_payload.get("iid")
    if project_id is None or merge_request_iid is None:
        return None

    return project_id, merge_request_iid, merge_request_payload


class _MergeRequestWebhookProcessorBase(_GitlabAbstractWebhookProcessor):
    """Shared merge-request selector webhook dispatch for MR and MR note hooks."""

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        return [ObjectKind.MERGE_REQUEST]

    async def _dispatch_merge_request_webhook(
        self,
        resource_config: ResourceConfig,
        context: MergeRequestWebhookDispatchContext,
    ) -> WebhookEventRawResults:
        config = cast(GitlabMergeRequestResourceConfig, resource_config)
        return await handle_merge_request_webhook_event(
            self._gitlab_webhook_client,
            config.selector,
            project_id=context.project_id,
            merge_request_iid=context.merge_request_iid,
            state=context.state,
            updated_at_raw=context.updated_at_raw,
            delete_payload=context.delete_payload,
            require_review_discussion=context.require_review_discussion,
        )
