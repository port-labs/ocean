import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from port_ocean.bootstrap import create_default_app
from port_ocean.utils.misc import get_integration_version
from port_ocean.context import ocean as ocean_context_module
from port_ocean.context.ocean import PortOceanContext
from port_ocean.ocean import Ocean
from port_ocean.utils import signal as signal_module
from port_ocean.utils.signal import SignalHandler
from werkzeug.local import LocalStack

_REPO_ROOT = Path(__file__).resolve().parents[2]
_FAKE_INTEGRATION = _REPO_ROOT / "integrations" / "fake-integration"
_PORT_CONFIG = {"client_id": "test-client", "client_secret": "test-secret"}


@pytest.fixture(autouse=True)
def reset_port_ocean_context(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ocean_context_module, "_port_ocean", PortOceanContext(None))


@pytest.fixture(autouse=True)
def fresh_signal_handler(monkeypatch: pytest.MonkeyPatch) -> SignalHandler:
    handler = SignalHandler()
    stack: LocalStack[SignalHandler] = LocalStack()
    stack.push(handler)
    monkeypatch.setattr(signal_module, "_signal_handler", stack)
    return handler


@pytest.fixture
def app() -> Ocean:
    with patch("port_ocean.bootstrap.get_integration_class", return_value=None):
        app = create_default_app(
            str(_FAKE_INTEGRATION), config_override={"port": _PORT_CONFIG}
        )
    assert isinstance(app, Ocean)
    return app


async def _never_finishes(*_: object) -> None:
    await asyncio.sleep(60)


async def test_syncs_in_the_background_without_any_configuration(app: Ocean) -> None:
    # Act
    with patch("port_ocean.ocean.sync_definitions", AsyncMock()) as sync:
        app._start_definitions_sync()
        sync.assert_not_awaited()
        assert app._definitions_sync_task is not None
        await app._definitions_sync_task

    # Assert
    sync.assert_awaited_once()
    assert sync.await_args is not None
    integration_root = _FAKE_INTEGRATION.resolve()
    assert sync.await_args.args == (
        app.port_client,
        type(app.integration),
        integration_root,
        get_integration_version(integration_root),
    )


async def test_definitions_sync_uses_sail_path_not_cwd(
    app: Ocean, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    with patch("port_ocean.ocean.sync_definitions", AsyncMock()) as sync:
        app._start_definitions_sync()
        assert app._definitions_sync_task is not None
        await app._definitions_sync_task
    integration_root = _FAKE_INTEGRATION.resolve()
    assert sync.await_args is not None
    assert sync.await_args.args[2] == integration_root


async def test_unexpected_failure_does_not_escape_the_task(app: Ocean) -> None:
    # Act
    with patch(
        "port_ocean.ocean.sync_definitions", AsyncMock(side_effect=RuntimeError("x"))
    ):
        app._start_definitions_sync()
        assert app._definitions_sync_task is not None
        await app._definitions_sync_task

    # Assert
    assert app._definitions_sync_task.exception() is None


async def test_startup_does_not_wait_and_shutdown_cancels_the_sync(
    app: Ocean, fresh_signal_handler: SignalHandler
) -> None:
    # Arrange
    app.initialize_app()
    lifespan = app.fast_api_app.router.lifespan_context
    with (
        patch("port_ocean.ocean.sync_definitions", _never_finishes),
        patch.object(app.port_client, "get_org_id", AsyncMock(return_value="org")),
        patch("port_ocean.ocean.setup_centralized_rate_limiter", AsyncMock()),
        patch("port_ocean.ocean.teardown_centralized_rate_limiter", AsyncMock()),
        patch.object(app.integration, "start", AsyncMock()) as start,
        patch.object(app, "_register_addons", AsyncMock()),
        patch.object(app, "_setup_status_heartbeat", AsyncMock()),
        patch.object(app, "_setup_scheduled_resync", AsyncMock()),
        patch.object(app, "resync_state_updater", None),
    ):
        # Act
        async with asyncio.timeout(5), lifespan(app.fast_api_app):
            start.assert_awaited_once()
            task = app._definitions_sync_task
            assert task is not None and not task.done()

    # Assert
    assert task.cancelled()
    assert app._definitions_sync_task is None
