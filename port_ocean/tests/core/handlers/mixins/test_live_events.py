from unittest.mock import AsyncMock, MagicMock

import pytest

from port_ocean.core.handlers.port_app_config.models import (
    EntityMapping,
    MappingsConfig,
    PortResourceConfig,
    ResourceConfig,
    Selector,
)
from port_ocean.core.handlers.webhook.webhook_event import WebhookEventRawResults
from port_ocean.core.integrations.mixins.live_events import LiveEventsMixin


def _repository_resource() -> ResourceConfig:
    return ResourceConfig(
        kind="repository",
        selector=Selector(query="true"),
        port=PortResourceConfig(
            entity=MappingsConfig(
                mappings=EntityMapping(
                    identifier=".name",
                    title=".name",
                    blueprint='"service"',
                    properties={},
                    relations={},
                )
            )
        ),
    )


def _raw_results(
    updated: list[dict[str, str]], deleted: list[dict[str, str]]
) -> WebhookEventRawResults:
    results = WebhookEventRawResults(
        updated_raw_results=updated, deleted_raw_results=deleted
    )
    results.resource = _repository_resource()
    return results


@pytest.fixture
def live_events_mixin() -> LiveEventsMixin:
    mixin = LiveEventsMixin()
    mixin._entity_processor = MagicMock()
    mixin._entities_state_applier = MagicMock()
    mixin.entity_processor_mock = mixin._entity_processor  # type: ignore[attr-defined]
    mixin.state_applier_mock = mixin._entities_state_applier  # type: ignore[attr-defined]
    mixin._send_webhook_raw_data_to_lakehouse = AsyncMock()  # type: ignore[method-assign]
    return mixin


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "updated,deleted",
    [
        ([{"name": "repo-one"}], []),
        ([], [{"name": "repo-one"}]),
        ([{"name": "repo-one"}], [{"name": "repo-two"}]),
        ([], []),
    ],
)
async def test_sync_raw_results_sends_raw_data_to_lakehouse_only(
    live_events_mixin: LiveEventsMixin,
    updated: list[dict[str, str]],
    deleted: list[dict[str, str]],
) -> None:
    webhook_results = [_raw_results(updated, deleted)]

    await live_events_mixin.sync_raw_results(webhook_results)

    live_events_mixin._send_webhook_raw_data_to_lakehouse.assert_awaited_once_with(  # type: ignore[attr-defined]
        webhook_results
    )
    live_events_mixin.entity_processor_mock.parse_items.assert_not_called()  # type: ignore[attr-defined]
    live_events_mixin.state_applier_mock.upsert.assert_not_called()  # type: ignore[attr-defined]
    live_events_mixin.state_applier_mock.delete.assert_not_called()  # type: ignore[attr-defined]
