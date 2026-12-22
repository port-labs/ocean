from pathlib import Path
from unittest.mock import patch

import pytest
from werkzeug.local import LocalStack

from port_ocean.bootstrap import create_default_app
from port_ocean.context import ocean as ocean_context_module
from port_ocean.context.ocean import PortOceanContext
from port_ocean.ocean import Ocean
from port_ocean.utils import signal as signal_module
from port_ocean.utils.signal import SignalHandler

_REPO_ROOT = Path(__file__).resolve().parents[2]
_FAKE_INTEGRATION = _REPO_ROOT / "integrations" / "fake-integration"

_PORT_CONFIG = {"client_id": "test-client", "client_secret": "test-secret"}


@pytest.fixture(autouse=True)
def reset_port_ocean_context(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        ocean_context_module,
        "_port_ocean",
        PortOceanContext(None),
    )


@pytest.fixture
def fresh_signal_handler(monkeypatch: pytest.MonkeyPatch) -> SignalHandler:
    handler = SignalHandler()
    stack: LocalStack[SignalHandler] = LocalStack()
    stack.push(handler)
    monkeypatch.setattr(signal_module, "_signal_handler", stack)
    return handler


def _handler_callbacks(handler: SignalHandler) -> list[object]:
    return [callback for callback, _priority in handler._handlers.values()]


@pytest.mark.parametrize(
    "event_listener_type,should_register",
    [
        ("WEBHOOKS_ONLY", False),
        ("ACTIONS_ONLY", False),
        ("ONCE", True),
        ("POLLING", True),
    ],
)
def test_report_resync_aborted_signal_registration(
    fresh_signal_handler: SignalHandler,
    event_listener_type: str,
    should_register: bool,
) -> None:
    with patch(
        "port_ocean.integration_settings.resolve.get_integration_class",
        return_value=None,
    ):
        app = create_default_app(
            str(_FAKE_INTEGRATION),
            config_override={
                "port": _PORT_CONFIG,
                "event_listener": {"type": event_listener_type},
            },
        )

    callbacks = _handler_callbacks(fresh_signal_handler)
    assert isinstance(app, Ocean)
    assert (app._report_resync_aborted in callbacks) is should_register
