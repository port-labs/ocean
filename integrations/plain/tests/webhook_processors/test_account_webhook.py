import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from port_ocean.core.handlers.port_app_config.models import (
    EntityMapping,
    MappingsConfig,
    PortResourceConfig,
    ResourceConfig,
    Selector,
)
from port_ocean.core.handlers.webhook.webhook_event import WebhookEvent

from plain.constants import (
    ACCOUNT_EVENTS,
    CUSTOMER_MEMBERSHIP_EVENTS,
    WEBHOOK_EVENT_TYPES,
    WEBHOOK_TARGET_VERSION,
)
from plain.exceptions import PlainEntityNotFoundError, PlainGraphQLError
from plain.utils import ObjectKind
from webhook_processors.account_webhook_processor import AccountWebhookProcessor
from webhook_processors.customer_webhook_processor import CustomerWebhookProcessor
from webhook_processors.utils import account_id_from_payload


def _event(event_type: str, payload: dict[str, Any]) -> WebhookEvent:
    event = WebhookEvent(
        trace_id="test",
        payload={"type": event_type, "payload": {"eventType": event_type, **payload}},
        headers={},
    )
    event._original_request = MagicMock()
    event._original_request.body = AsyncMock(return_value=b"{}")
    return event


def _resource_config(kind: str, **selector_options: Any) -> ResourceConfig:
    selector = Selector(query="true")
    for name, value in selector_options.items():
        object.__setattr__(selector, name, value)
    return ResourceConfig(
        kind=kind,
        selector=selector,
        port=PortResourceConfig(
            entity=MappingsConfig(
                mappings=EntityMapping(
                    identifier=".id",
                    title=".id",
                    blueprint='"x"',
                    icon=None,
                    team=None,
                    properties={},
                )
            ),
            itemsToParse=None,
        ),
    )


async def _handle(
    event_type: str,
    payload: dict[str, Any],
    client_result: Any = None,
    **selector_options: Any,
) -> tuple[Any, MagicMock]:
    processor = AccountWebhookProcessor(_event(event_type, payload))
    with patch("webhook_processors.account_webhook_processor.PlainClient") as cls:
        client = cls.return_value
        if isinstance(client_result, Exception):
            client.get_account = AsyncMock(side_effect=client_result)
        else:
            client.get_account = AsyncMock(
                return_value=(
                    client_result
                    if client_result is not None
                    else {
                        "id": "te_1",
                        "name": "Acme",
                        "source": "HUBSPOT",
                        "fields": {},
                    }
                )
            )
        result = await processor.handle_event(
            processor.event.payload,
            _resource_config(ObjectKind.ACCOUNT, **selector_options),
        )
    return result, client


ACCOUNT = {"id": "te_1"}
FIELD = {"id": "tef_1", "accountId": "te_1", "externalFieldId": "lifecyclestage"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("event_type", "payload"),
    [
        ("account.account_created", {"account": ACCOUNT}),
        (
            "account.account_updated",
            {"account": ACCOUNT, "previousAccount": ACCOUNT},
        ),
        ("account.account_field_created", {"accountField": FIELD}),
        (
            "account.account_field_updated",
            {"accountField": FIELD, "previousAccountField": FIELD},
        ),
        ("account.account_field_deleted", {"previousAccountField": FIELD}),
    ],
)
async def test_upsert_events_refetch_the_whole_account(
    event_type: str, payload: dict[str, Any]
) -> None:
    result, client = await _handle(event_type, payload)

    client.get_account.assert_awaited_once_with("te_1", None)
    assert result.updated_raw_results == [
        {"id": "te_1", "name": "Acme", "source": "HUBSPOT", "fields": {}}
    ]
    assert result.deleted_raw_results == []


@pytest.mark.asyncio
async def test_account_deleted_removes_the_entity_without_fetching() -> None:
    result, client = await _handle(
        "account.account_deleted", {"previousAccount": ACCOUNT}
    )

    client.get_account.assert_not_awaited()
    assert result.updated_raw_results == []
    assert result.deleted_raw_results == [{"id": "te_1"}]


@pytest.mark.asyncio
async def test_an_account_that_no_longer_exists_is_deleted() -> None:
    result, _ = await _handle(
        "account.account_updated",
        {"account": ACCOUNT},
        PlainEntityNotFoundError("account", "te_1"),
    )

    assert result.updated_raw_results == []
    assert result.deleted_raw_results == [{"id": "te_1"}]


@pytest.mark.asyncio
async def test_other_fetch_errors_are_not_swallowed() -> None:
    with pytest.raises(PlainGraphQLError):
        await _handle(
            "account.account_updated",
            {"account": ACCOUNT},
            PlainGraphQLError([{"message": "boom"}]),
        )


@pytest.mark.asyncio
async def test_field_ids_selector_is_used_for_the_refetch() -> None:
    _, client = await _handle(
        "account.account_updated",
        {"account": ACCOUNT},
        field_ids=["lifecyclestage"],
    )
    client.get_account.assert_awaited_once_with("te_1", ["lifecyclestage"])


@pytest.mark.asyncio
async def test_accounts_from_other_sources_are_skipped() -> None:
    result, _ = await _handle(
        "account.account_updated",
        {"account": ACCOUNT},
        sources=["SALESFORCE"],
    )
    assert result.updated_raw_results == []
    assert result.deleted_raw_results == []

    selected, _ = await _handle(
        "account.account_updated", {"account": ACCOUNT}, sources=["HUBSPOT"]
    )
    assert len(selected.updated_raw_results) == 1


@pytest.mark.asyncio
async def test_an_event_without_an_account_id_is_skipped() -> None:
    result, client = await _handle("account.account_updated", {})
    client.get_account.assert_not_awaited()
    assert result.updated_raw_results == [] and result.deleted_raw_results == []


@pytest.mark.asyncio
async def test_a_burst_of_field_events_fetches_the_account_once_per_burst() -> None:
    processor = AccountWebhookProcessor(
        _event("account.account_field_updated", {"accountField": FIELD})
    )
    release = asyncio.Event()
    calls = {"n": 0}

    async def get_account(account_id: str, field_ids: Any = None) -> dict[str, Any]:
        calls["n"] += 1
        await release.wait()
        return {"id": account_id, "name": "Acme", "fields": {}}

    with patch("webhook_processors.account_webhook_processor.PlainClient") as cls:
        cls.return_value.get_account = get_account
        config = _resource_config(ObjectKind.ACCOUNT)
        tasks = [
            asyncio.create_task(processor.handle_event(processor.event.payload, config))
            for _ in range(10)
        ]
        await asyncio.sleep(0.01)
        release.set()
        results = await asyncio.gather(*tasks)

    assert all(len(r.updated_raw_results) == 1 for r in results)
    assert calls["n"] == 2  # the first fetch, plus one shared by the other nine


@pytest.mark.asyncio
async def test_membership_change_refreshes_the_customer() -> None:
    processor = CustomerWebhookProcessor(
        _event(
            "account.account_membership_changed",
            {"changeType": "added", "customer": {"id": "c_1"}, "account": ACCOUNT},
        )
    )
    with patch("webhook_processors.customer_webhook_processor.PlainClient") as cls:
        cls.return_value.get_customer = AsyncMock(
            return_value={"id": "c_1", "accountMemberships": {"edges": []}}
        )
        result = await processor.handle_event(
            processor.event.payload, _resource_config(ObjectKind.CUSTOMER)
        )

    cls.return_value.get_customer.assert_awaited_once_with("c_1")
    assert result.updated_raw_results[0]["id"] == "c_1"
    assert result.deleted_raw_results == []


def test_account_id_is_found_in_every_account_event_shape() -> None:
    assert account_id_from_payload({"account": {"id": "te_1"}}) == "te_1"
    assert account_id_from_payload({"previousAccount": {"id": "te_2"}}) == "te_2"
    assert account_id_from_payload({"accountField": {"accountId": "te_3"}}) == "te_3"
    assert (
        account_id_from_payload({"previousAccountField": {"accountId": "te_4"}})
        == "te_4"
    )
    assert account_id_from_payload({}) is None
    assert account_id_from_payload({"accountField": {"accountId": ""}}) is None


def test_account_events_are_subscribed_on_a_version_that_delivers_them() -> None:
    assert ACCOUNT_EVENTS <= set(WEBHOOK_EVENT_TYPES)
    assert CUSTOMER_MEMBERSHIP_EVENTS <= set(WEBHOOK_EVENT_TYPES)
    # Plain delivers account events from 2026-10-06 on.
    assert WEBHOOK_TARGET_VERSION >= "2026-10-06"
    # The tenant refresh no longer needs its own subscription entry.
    assert "thread.thread_tenant_updated" in WEBHOOK_EVENT_TYPES
