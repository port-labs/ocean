import asyncio
from typing import Any, cast

import httpx
from loguru import logger
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEventRawResults,
)
from pydantic.v1 import BaseModel, Extra

from gitlab.webhook.webhook_processors._merge_request_webhook_processor_base import (
    MergeRequestWebhookDispatchContext,
    _MergeRequestWebhookProcessorBase,
)
from integration import GitlabMergeRequestResourceConfig

# Each refresh fans out into several GitLab calls when enrichments are enabled.
_MAX_CONCURRENT_MERGE_REQUEST_REFRESHES = 5


class PipelineMergeRequestRef(BaseModel):
    """A Pipeline Hook ``merge_request`` or a listed merge request of the pipeline's branch."""

    iid: int
    state: str
    target_project_id: int | None = None
    updated_at: str | None = None

    class Config:
        extra = Extra.allow


class PipelineHookAttributes(BaseModel):
    id: int
    ref: str | None = None
    tag: bool = False

    class Config:
        extra = Extra.allow


class PipelineHookProject(BaseModel):
    id: int

    class Config:
        extra = Extra.allow


class PipelineHookPayload(BaseModel):
    object_attributes: PipelineHookAttributes
    project: PipelineHookProject
    merge_request: PipelineMergeRequestRef | None = None

    class Config:
        extra = Extra.allow


class MergeRequestPipelineWebhookProcessor(_MergeRequestWebhookProcessorBase):
    """Refresh the merge requests a pipeline belongs to so __checksSummary stays current."""

    events = ["pipeline"]
    hooks = ["Pipeline Hook"]

    async def validate_payload(self, payload: EventPayload) -> bool:
        return not ({"object_kind", "project", "object_attributes"} - payload.keys())

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        selector = cast(GitlabMergeRequestResourceConfig, resource_config).selector
        if not selector.enrich_with_head_checks:
            logger.debug(
                "Skipping merge request pipeline event; enrichWithHeadChecks is false"
            )
            return WebhookEventRawResults(
                updated_raw_results=[], deleted_raw_results=[]
            )

        event = PipelineHookPayload.parse_obj(payload)
        contexts = await self._get_dispatch_contexts(event)

        semaphore = asyncio.Semaphore(_MAX_CONCURRENT_MERGE_REQUEST_REFRESHES)

        async def refresh(
            context: MergeRequestWebhookDispatchContext,
        ) -> WebhookEventRawResults:
            async with semaphore:
                return await self._dispatch_merge_request_webhook(
                    resource_config, context
                )

        # Merge requests of one branch are independent: one failed refresh must not drop the others.
        results = await asyncio.gather(
            *(refresh(context) for context in contexts), return_exceptions=True
        )

        updated: list[dict[str, Any]] = []
        deleted: list[dict[str, Any]] = []
        errors: list[httpx.HTTPError] = []
        for context, result in zip(contexts, results):
            if isinstance(result, httpx.HTTPError):
                logger.warning(
                    f"Failed to refresh merge request {context.project_id}!"
                    f"{context.merge_request_iid} for pipeline "
                    f"{event.object_attributes.id}: {result}"
                )
                errors.append(result)
                continue
            if isinstance(result, BaseException):
                raise result
            updated.extend(result.updated_raw_results)
            deleted.extend(result.deleted_raw_results)

        if errors and len(errors) == len(contexts):
            raise errors[0]

        return WebhookEventRawResults(
            updated_raw_results=updated, deleted_raw_results=deleted
        )

    async def _get_dispatch_contexts(
        self, event: PipelineHookPayload
    ) -> list[MergeRequestWebhookDispatchContext]:
        pipeline = event.object_attributes
        project_id = event.project.id

        if event.merge_request is not None:
            merge_request = event.merge_request
            target_project_id = merge_request.target_project_id or project_id
            # The hook's merge_request has no updated_at for the updatedAfter window,
            # and resync only builds head checks for open merge requests.
            if merge_request.state != "opened":
                logger.debug(
                    f"Skipping pipeline {pipeline.id} for merge request "
                    f"{target_project_id}!{merge_request.iid} in state {merge_request.state}"
                )
                return []
            logger.info(
                f"Handling pipeline {pipeline.id} webhook for merge request "
                f"{target_project_id}!{merge_request.iid}"
            )
            return [
                MergeRequestWebhookDispatchContext(
                    project_id=target_project_id,
                    merge_request_iid=merge_request.iid,
                    state=merge_request.state,
                    delete_payload=merge_request.dict(exclude_unset=True),
                )
            ]

        if pipeline.tag or not pipeline.ref:
            logger.debug(
                f"Skipping pipeline {pipeline.id} in project {project_id}; "
                "not a branch or merge request pipeline"
            )
            return []

        merge_requests = (
            await self._gitlab_webhook_client.get_open_merge_requests_for_source_branch(
                project_id, pipeline.ref
            )
        )
        logger.info(
            f"Handling pipeline {pipeline.id} webhook on branch {pipeline.ref} of project "
            f"{project_id}; found {len(merge_requests)} open merge requests"
        )
        contexts = []
        for raw_merge_request in merge_requests:
            merge_request = PipelineMergeRequestRef.parse_obj(raw_merge_request)
            contexts.append(
                MergeRequestWebhookDispatchContext(
                    project_id=project_id,
                    merge_request_iid=merge_request.iid,
                    state=merge_request.state,
                    updated_at_raw=merge_request.updated_at,
                    delete_payload=raw_merge_request,
                )
            )
        return contexts
