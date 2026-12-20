"""`on_resync_complete` hooks run when a resync handed its data off to the DSP."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from port_ocean.clients.port.types import UserAgentType
from port_ocean.context.ocean import PortOceanContext
from port_ocean.core.handlers.port_app_config.models import (
    PortAppConfig,
    ResourceConfig,
)
from port_ocean.core.integrations.mixins import SyncRawMixin
from port_ocean.ocean import Ocean

SYNC_RAW = "port_ocean.core.integrations.mixins.sync_raw"


def _resource() -> ResourceConfig:
    return ResourceConfig.parse_obj(
        {
            "kind": "pr",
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
        return_value=PortAppConfig(resources=[_resource()])
    )
    sync_raw_mixin._port_app_config_handler = handler
    return sync_raw_mixin


@pytest.fixture
def calls(mock_ocean: Ocean) -> list[str]:
    """Order in which the lifecycle notifications and the hook were awaited."""
    order: list[str] = []

    def record(name: str) -> AsyncMock:
        async def _record(*_: object, **__: object) -> None:
            order.append(name)

        return AsyncMock(side_effect=_record)

    client = MagicMock()
    client.notify_resync_started = record("started")
    client.notify_resync_finished = record("finished")
    client.notify_resync_failed = record("failed")
    client.notify_resync_aborted = record("aborted")
    client.get_resync_status = AsyncMock(return_value="running")
    mock_ocean.lifecycle_client = client
    mock_ocean.config.integration.identifier = "integration-id"
    mock_ocean.config.integration.type = "integration-type"
    mock_ocean.metrics.report_sync_metrics = AsyncMock(return_value=None)  # type: ignore[method-assign]
    mock_ocean.metrics.report_kind_sync_metrics = AsyncMock(return_value=None)  # type: ignore[method-assign]
    mock_ocean.metrics.send_metrics_to_webhook = AsyncMock(return_value=None)  # type: ignore[method-assign]
    return order


def _register_hook(mixin: SyncRawMixin, calls: list[str]) -> AsyncMock:
    async def _hook() -> None:
        calls.append("hook")

    hook = AsyncMock(side_effect=_hook)
    mixin.on_resync_complete(hook)
    return hook


async def _resync(mixin: SyncRawMixin) -> object:
    with patch(f"{SYNC_RAW}.is_dsp_mode_enabled", AsyncMock(return_value=True)):
        return await mixin.sync_raw_all(user_agent_type=UserAgentType.exporter)


async def test_the_hook_runs_once_after_a_successful_dsp_resync(
    mixin: SyncRawMixin, calls: list[str]
) -> None:
    hook = _register_hook(mixin, calls)
    mixin.process_resource = AsyncMock(return_value=([], []))  # type: ignore[method-assign]

    assert await _resync(mixin) is True

    hook.assert_awaited_once()
    assert calls == ["started", "finished", "hook"]


async def test_the_hook_does_not_run_when_the_resync_fails(
    mixin: SyncRawMixin, calls: list[str]
) -> None:
    hook = _register_hook(mixin, calls)
    mixin.process_resource = AsyncMock(side_effect=RuntimeError("boom"))  # type: ignore[method-assign]

    with pytest.raises(RuntimeError):
        await _resync(mixin)

    hook.assert_not_awaited()
    assert calls == ["started", "failed"]


async def test_the_hook_does_not_run_when_the_resync_is_cancelled(
    mixin: SyncRawMixin, calls: list[str]
) -> None:
    hook = _register_hook(mixin, calls)
    mixin.process_resource = AsyncMock(side_effect=asyncio.CancelledError())  # type: ignore[method-assign]

    with pytest.raises(asyncio.CancelledError):
        await _resync(mixin)

    hook.assert_not_awaited()
    assert calls == ["started", "aborted"]


async def test_the_hook_does_not_run_when_a_kind_reports_errors(
    mixin: SyncRawMixin, calls: list[str]
) -> None:
    hook = _register_hook(mixin, calls)
    mixin.process_resource = AsyncMock(return_value=([], [RuntimeError("kind failed")]))  # type: ignore[method-assign]

    assert await _resync(mixin) is True

    hook.assert_not_awaited()
    assert calls == ["started", "finished"]


async def test_every_registered_hook_runs_in_registration_order(
    mixin: SyncRawMixin, calls: list[str]
) -> None:
    async def _first() -> None:
        calls.append("hook-1")

    async def _second() -> None:
        calls.append("hook-2")

    mixin.on_resync_complete(_first)
    mixin.on_resync_complete(_second)
    mixin.process_resource = AsyncMock(return_value=([], []))  # type: ignore[method-assign]

    assert await _resync(mixin) is True

    assert calls == ["started", "finished", "hook-1", "hook-2"]


async def test_a_resync_without_hooks_still_succeeds(
    mixin: SyncRawMixin, calls: list[str]
) -> None:
    mixin.process_resource = AsyncMock(return_value=([], []))  # type: ignore[method-assign]

    assert await _resync(mixin) is True

    assert calls == ["started", "finished"]


async def test_a_raising_hook_propagates_after_the_resync_was_reported_finished(
    mixin: SyncRawMixin, calls: list[str]
) -> None:
    async def _boom() -> None:
        calls.append("hook")
        raise RuntimeError("hook failed")

    mixin.on_resync_complete(_boom)
    mixin.process_resource = AsyncMock(return_value=([], []))  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="hook failed"):
        await _resync(mixin)

    assert calls == ["started", "finished", "hook"]


async def test_the_hook_is_skipped_when_only_some_kinds_report_errors(
    mixin: SyncRawMixin, calls: list[str]
) -> None:
    hook = _register_hook(mixin, calls)
    mixin.process_resource = AsyncMock(  # type: ignore[method-assign]
        side_effect=[([], []), ([], [RuntimeError("kind failed")])]
    )
    handler = MagicMock()
    handler.get_port_app_config = AsyncMock(
        return_value=PortAppConfig(resources=[_resource(), _resource()])
    )
    mixin._port_app_config_handler = handler

    assert await _resync(mixin) is True

    hook.assert_not_awaited()
    assert calls == ["started", "finished"]
