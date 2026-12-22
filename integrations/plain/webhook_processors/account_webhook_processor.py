from __future__ import annotations

from loguru import logger
from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)

from plain.client import PlainClient
from plain.coalescing import CoalescedFetcher
from plain.constants import ACCOUNT_DELETE_EVENTS, ACCOUNT_EVENTS
from plain.exceptions import PlainEntityNotFoundError
from plain.utils import ObjectKind
from webhook_processors.plain_abstract_webhook_processor import (
    PlainAbstractWebhookProcessor,
)
from webhook_processors.utils import account_id_from_payload, event_payload, event_type

# Plain can send many events for one account in a row (for example a HubSpot sync
# updating several fields); the full account is fetched once per burst.
_account_fetcher = CoalescedFetcher()


class AccountWebhookProcessor(PlainAbstractWebhookProcessor):
    """Keep accounts in sync from Plain's ``account.*`` events.

    The event payloads hold only part of an account (no tier, no other fields),
    so an upsert re-fetches the whole account.
    """

    async def _should_process_event(self, event: WebhookEvent) -> bool:
        return event_type(event.payload) in ACCOUNT_EVENTS

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        return [ObjectKind.ACCOUNT]

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        account_id = account_id_from_payload(event_payload(payload))
        if not account_id:
            logger.warning("Plain account webhook has no account id; skipping")
            return WebhookEventRawResults(
                updated_raw_results=[], deleted_raw_results=[]
            )

        if event_type(payload) in ACCOUNT_DELETE_EVENTS:
            logger.info("Deleting Plain account {}", account_id)
            return WebhookEventRawResults(
                updated_raw_results=[], deleted_raw_results=[{"id": account_id}]
            )

        field_ids = getattr(resource_config.selector, "field_ids", None)
        sources = getattr(resource_config.selector, "sources", None)
        client = PlainClient()
        try:
            account = await _account_fetcher.fetch(
                account_id, lambda: client.get_account(account_id, field_ids)
            )
        except PlainEntityNotFoundError:
            logger.info("Plain account {} no longer exists; deleting it", account_id)
            return WebhookEventRawResults(
                updated_raw_results=[], deleted_raw_results=[{"id": account_id}]
            )

        if sources and account.get("source") not in sources:
            logger.info(
                "Skipping Plain account {}: source {} is not selected",
                account_id,
                account.get("source"),
            )
            return WebhookEventRawResults(
                updated_raw_results=[], deleted_raw_results=[]
            )

        logger.info("Upserting Plain account {}", account_id)
        return WebhookEventRawResults(
            updated_raw_results=[account], deleted_raw_results=[]
        )
