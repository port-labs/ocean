"""Resync-level lifecycle notifications sent by `sync_raw_all` on the DSP path."""

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from port_ocean.clients.port.types import UserAgentType
from port_ocean.context.event import EventType, event, event_context
from port_ocean.context.ocean import PortOceanContext
from port_ocean.core.handlers.port_app_config.models import (
    PortAppConfig,
    ResourceConfig,
)
from port_ocean.core.integrations.mixins import SyncRawMixin
from port_ocean.ocean import Ocean

SYNC_RAW = "port_ocean.core.integrations.mixins.sync_raw"


def _resource(kind: str) -> ResourceConfig:
    return ResourceConfig.parse_obj(
        {
            "kind": kind,
            "selector": {"query": "true"},
            "port": {
                "entity": {
                    "mappings": {
                        "identifier": ".id",
                        "blueprint": '"service"',
                        "properties": {},
                    }
                }
            },
        }
    )


@pytest.fixture
def mixin(mock_context: PortOceanContext) -> SyncRawMixin:
    sync_raw_mixin = SyncRawMixin()
    sync_raw_mixin._entity_processor = MagicMock()
    sync_raw_mixin._entities_state_applier = MagicMock()
    handler = MagicMock()
    handler.get_port_app_config = AsyncMock(
        return_value=PortAppConfig(resources=[_resource("pr"), _resource("issue")])
    )
    sync_raw_mixin._port_app_config_handler = handler
    return sync_raw_mixin


@pytest.fixture
def lifecycle_client(mock_ocean: Ocean) -> MagicMock:
    client = MagicMock()
    client.notify_resync_started = AsyncMock()
    client.notify_resync_finished = AsyncMock()
    client.notify_resync_failed = AsyncMock()
    client.notify_resync_aborted = AsyncMock()
    client.get_resync_status = AsyncMock(return_value="running")
    mock_ocean.lifecycle_client = client
    mock_ocean.config.integration.identifier = "integration-id"
    mock_ocean.config.integration.type = "integration-type"
    mock_ocean.metrics.report_sync_metrics = AsyncMock(return_value=None)  # type: ignore[method-assign]
    mock_ocean.metrics.report_kind_sync_metrics = AsyncMock(return_value=None)  # type: ignore[method-assign]
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore[method-assign]
    return client


def _assert_only(client: MagicMock, notified: str) -> None:
    for name in ("finished", "failed", "aborted"):
        mock = getattr(client, f"notify_resync_{name}")
        if name == notified:
            mock.assert_awaited_once()
        else:
            mock.assert_not_awaited()


async def _run(mixin: SyncRawMixin) -> Any:
    with patch(f"{SYNC_RAW}.is_dsp_mode_enabled", AsyncMock(return_value=True)):
        return await mixin.sync_raw_all(user_agent_type=UserAgentType.exporter)


async def test_a_clean_resync_is_reported_finished(
    mixin: SyncRawMixin, lifecycle_client: MagicMock
) -> None:
    mixin.process_resource = AsyncMock(return_value=([], []))  # type: ignore[method-assign]

    assert await _run(mixin) is True

    started = lifecycle_client.notify_resync_started.await_args.kwargs
    finished = lifecycle_client.notify_resync_finished.await_args.kwargs
    assert started["resync_id"] == finished["resync_id"]
    _assert_only(lifecycle_client, "finished")


async def test_a_failed_kind_marks_the_resync_failed_but_still_notifies_finished(
    mixin: SyncRawMixin, lifecycle_client: MagicMock
) -> None:
    mixin.process_resource = AsyncMock(  # type: ignore[method-assign]
        side_effect=[([], [RuntimeError("kind failed")]), ([], [])]
    )

    assert await _run(mixin) is False

    _assert_only(lifecycle_client, "finished")


async def test_an_unexpected_error_is_reported_failed_and_raised(
    mixin: SyncRawMixin, lifecycle_client: MagicMock
) -> None:
    mixin.process_resource = AsyncMock(side_effect=RuntimeError("boom"))  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="boom"):
        await _run(mixin)

    _assert_only(lifecycle_client, "failed")
    failed = lifecycle_client.notify_resync_failed.await_args.kwargs
    assert failed["resync_id"] == (
        lifecycle_client.notify_resync_started.await_args.kwargs["resync_id"]
    )


async def test_a_cancelled_resync_is_reported_aborted_and_cancellation_propagates(
    mixin: SyncRawMixin, lifecycle_client: MagicMock
) -> None:
    mixin.process_resource = AsyncMock(side_effect=asyncio.CancelledError())  # type: ignore[method-assign]

    with pytest.raises(asyncio.CancelledError):
        await _run(mixin)

    _assert_only(lifecycle_client, "aborted")


async def test_an_externally_aborted_resync_does_not_report_back(
    mixin: SyncRawMixin, lifecycle_client: MagicMock
) -> None:
    async def abort_from_outside(*_: Any, **__: Any) -> None:
        event.abort(external_abort=True)
        raise asyncio.CancelledError()

    mixin.process_resource = AsyncMock(side_effect=abort_from_outside)  # type: ignore[method-assign]

    assert await _run(mixin) is None

    lifecycle_client.notify_resync_started.assert_awaited_once()
    for name in ("finished", "failed", "aborted"):
        getattr(lifecycle_client, f"notify_resync_{name}").assert_not_awaited()


async def test_an_aborted_lifecycle_status_marks_the_event_as_externally_aborted(
    mixin: SyncRawMixin, lifecycle_client: MagicMock
) -> None:
    lifecycle_client.get_resync_status = AsyncMock(side_effect=["running", "aborted"])

    with patch(f"{SYNC_RAW}.LIFECYCLE_ABORT_POLL_INTERVAL_SECONDS", 0):
        async with event_context(EventType.RESYNC, trigger_type="machine"):
            await mixin._poll_for_lifecycle_abort(event.id)

            assert event.aborted
            assert event.external_abort

    assert lifecycle_client.get_resync_status.await_count == 2
