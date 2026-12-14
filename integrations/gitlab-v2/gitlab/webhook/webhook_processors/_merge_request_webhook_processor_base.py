from datetime import UTC
from typing import Any, cast

from dateutil import parser
from loguru import logger
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)
from pydantic.v1 import BaseModel

from gitlab.helpers.utils import ObjectKind
from gitlab.webhook.webhook_processors._gitlab_abstract_webhook_processor import (
    _GitlabAbstractWebhookProcessor,
)
from integration import GitlabMergeRequestResourceConfig


class MergeRequestWebhookDispatchContext(BaseModel):
    project_id: int
    merge_request_iid: int
    state: str
    updated_at_raw: str | None = None
    delete_payload: dict[str, Any]
    require_review_discussion: bool = False

    class Config:
        allow_mutation = False


class MergeRequestNoteWebhookRef(BaseModel):
    """Parsed project + MR identifiers from a Note Hook payload."""

    project_id: int
    merge_request_iid: int
    merge_request_payload: dict[str, Any]

    class Config:
        allow_mutation = False

    @classmethod
    def from_payload(cls, payload: EventPayload) -> "MergeRequestNoteWebhookRef | None":
        merge_request_payload = payload.get("merge_request")
        project = payload.get("project")
        if not isinstance(merge_request_payload, dict) or not isinstance(project, dict):
            return None

        project_id = project.get("id")
        merge_request_iid = merge_request_payload.get("iid")
        if project_id is None or merge_request_iid is None:
            return None

        return cls(
            project_id=int(project_id),
            merge_request_iid=int(merge_request_iid),
            merge_request_payload=merge_request_payload,
        )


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
        selector = config.selector

        if (
            context.require_review_discussion
            and not selector.enrich_with_review_discussion
        ):
            logger.debug(
                "Skipping merge request note event; enrichWithReviewDiscussion is false"
            )
            return WebhookEventRawResults(
                updated_raw_results=[], deleted_raw_results=[]
            )

        if context.state not in selector.states:
            logger.info(
                f"Deleting merge request {context.merge_request_iid} as current state "
                f"{context.state} does not match configured states {selector.states}."
            )
            return WebhookEventRawResults(
                updated_raw_results=[],
                deleted_raw_results=[context.delete_payload],
            )

        if context.updated_at_raw and context.state != "opened":
            updated_at = parser.parse(context.updated_at_raw).replace(tzinfo=UTC)
            if updated_at < selector.updated_after_datetime:
                logger.info(
                    f"Deleting merge request {context.merge_request_iid} as updated at "
                    f"{updated_at} is before {selector.updated_after_datetime}"
                )
                return WebhookEventRawResults(
                    updated_raw_results=[],
                    deleted_raw_results=[context.delete_payload],
                )

        merge_request = await self._gitlab_webhook_client.get_merge_request(
            context.project_id,
            context.merge_request_iid,
            enrich_with_commits=selector.enrich_with_commits,
            enrich_with_review_discussion=selector.enrich_with_review_discussion,
            coding_agent_usernames=tuple(selector.coding_agent_usernames),
        )
        if not merge_request:
            logger.warning(
                f"Merge request {context.merge_request_iid} in project {context.project_id} "
                "was not found, skipping upsert"
            )
            return WebhookEventRawResults(
                updated_raw_results=[],
                deleted_raw_results=[],
            )

        return WebhookEventRawResults(
            updated_raw_results=[merge_request],
            deleted_raw_results=[],
        )
