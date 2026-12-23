import uuid

from loguru import logger
from port_ocean.core.handlers.webhook.webhook_event import WebhookEventRawResults
from port_ocean.core.integrations.mixins.handler import HandlerMixin
from port_ocean.core.integrations.mixins.utils import (
    build_live_event_entry,
    post_live_event_batch_to_lakehouse,
)
from port_ocean.core.models import (
    LakehouseDataEntry,
    LakehouseOperation,
)


class LiveEventsMixin(HandlerMixin):

    async def sync_raw_results(
        self, webhook_events_raw_result: list[WebhookEventRawResults]
    ) -> None:
        """Process the webhook event raw results collected from multiple processors and export it.

        Args:
            webhook_events_raw_result: List of WebhookEventRawResults objects to process
        """
        await self._send_webhook_raw_data_to_lakehouse(webhook_events_raw_result)

    async def _send_webhook_raw_data_to_lakehouse(
        self,
        webhook_events_raw_result: list[WebhookEventRawResults],
    ) -> None:
        """Send webhook raw data to lakehouse API with operation metadata.

        Sends ALL raw data before transformation to maintain audit trail,
        similar to how resync sends all raw data regardless of selector/mapping results.

        Both upserted and deleted items for the same webhook event are batched into a
        single POST request so the lakehouse can correlate them under one event ID.

        Lakehouse ingest is required on the DSP path: post failures propagate and
        block webhook processing (same as resync raw delivery).

        Args:
            webhook_events_raw_result: List of WebhookEventRawResults objects to send to lakehouse
        """
        data_entries: list[LakehouseDataEntry] = []
        batch_kind = ""
        batch_event_id: str | None = None
        batch_resync_start = None
        for webhook_event_raw_result in webhook_events_raw_result:
            if not webhook_event_raw_result.has_resource:
                continue
            event_id = webhook_event_raw_result._webhook_trace_id
            if not event_id:
                logger.warning("Skipping lakehouse send - no trace_id available")
                continue
            kind = webhook_event_raw_result.resource.kind
            batch_kind = kind
            batch_event_id = event_id
            batch_resync_start = webhook_event_raw_result.created_at

            resource_index = (
                webhook_event_raw_result.resource_index
                if webhook_event_raw_result.resource_index is not None
                else 0
            )

            if webhook_event_raw_result.updated_raw_results:
                data_entries.append(
                    build_live_event_entry(
                        webhook_event_raw_result.updated_raw_results,
                        LakehouseOperation.UPSERT,
                        resource_index,
                        webhook_event_raw_result.resource,
                    )
                )
            if webhook_event_raw_result.deleted_raw_results:
                data_entries.append(
                    build_live_event_entry(
                        webhook_event_raw_result.deleted_raw_results,
                        LakehouseOperation.DELETE,
                        resource_index,
                        webhook_event_raw_result.resource,
                    )
                )

            logger.debug(
                f"Sending {len(data_entries)} data entries to lakehouse",
                event_id=event_id,
                kind=kind,
            )
        if not data_entries:
            return
        await post_live_event_batch_to_lakehouse(
            sync_id=batch_event_id or str(uuid.uuid4()),
            kind=batch_kind,
            data_entries=data_entries,
            resync_start_time=batch_resync_start,
            event_id=batch_event_id,
            fatal=True,
        )
