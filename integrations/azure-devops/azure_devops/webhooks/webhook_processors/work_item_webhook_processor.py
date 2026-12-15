from typing import Any

from loguru import logger
from azure_devops.webhooks.webhook_processors.base_processor import (
    AzureDevOpsBaseWebhookProcessor,
)
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)
from azure_devops.misc import Kind
from azure_devops.webhooks.events import WorkItemEvents


class WorkItemWebhookProcessor(AzureDevOpsBaseWebhookProcessor):

    @staticmethod
    def _get_work_item_id(event_type: str, resource: dict[str, Any]) -> Any:
        """Return the work item ID for the given event type."""
        key = "workItemId" if event_type == WorkItemEvents.WORK_ITEM_UPDATED else "id"
        return resource[key]

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        return [Kind.WORK_ITEM]

    async def validate_payload(self, payload: EventPayload) -> bool:
        if not await super().validate_payload(payload):
            return False

        event_type = payload["eventType"]
        resource = payload["resource"]

        try:
            self._get_work_item_id(event_type, resource)
            project_id = payload["resourceContainers"]["project"]["id"]
        except (KeyError, TypeError) as e:
            logger.warning(
                "Invalid work item webhook payload for event %s: "
                "required field missing or invalid (%s)",
                event_type,
                e,
            )
            return False

        return project_id is not None

    async def should_process_event(self, event: WebhookEvent) -> bool:
        try:
            event_type = event.payload["eventType"]
            return bool(WorkItemEvents(event_type))
        except (KeyError, ValueError):
            return False

    async def _handle_webhook_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        client = self._get_client_for_webhook(payload)
        resource = payload["resource"]
        event_type = payload["eventType"]
        work_item_id = self._get_work_item_id(event_type, resource)
        project_id = payload["resourceContainers"]["project"]["id"]

        if await self._is_project_excluded(project_id):
            logger.info(
                f"Work item {work_item_id} skipped - project {project_id} matched excludedTags"
            )
            return WebhookEventRawResults(
                updated_raw_results=[], deleted_raw_results=[]
            )

        project = await client.get_single_project(project_id)
        if not project:
            logger.warning(
                f"Project with ID {project_id} not found, cannot enrich work item"
            )
            return WebhookEventRawResults(
                updated_raw_results=[], deleted_raw_results=[]
            )

        # Handle work item deletion
        if event_type == WorkItemEvents.WORK_ITEM_DELETED:
            logger.info(f"Work item {work_item_id} deleted, returning for deletion")
            deleted_work_item = {
                "id": work_item_id,
            }
            return WebhookEventRawResults(
                updated_raw_results=[], deleted_raw_results=[deleted_work_item]
            )

        # For created, updated, restored and commented events, fetch the full work item
        try:
            work_item = await client.get_work_item(project_id, work_item_id)

            if not work_item:
                logger.warning(
                    f"Work item with ID {work_item_id} not found in project {project_id}"
                )
                return WebhookEventRawResults(
                    updated_raw_results=[], deleted_raw_results=[]
                )

            # Add project context to work item
            work_item["__projectId"] = project_id
            work_item["__project"] = project

            return WebhookEventRawResults(
                updated_raw_results=[work_item], deleted_raw_results=[]
            )
        except Exception as e:
            logger.error(f"Error processing work item webhook event: {e}")
            return WebhookEventRawResults(
                updated_raw_results=[], deleted_raw_results=[]
            )
