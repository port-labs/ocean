"""Ocean context for unit tests.

Initialized at import time so ``main`` decorators keep the original handlers.
"""

from collections.abc import Iterator
from unittest.mock import MagicMock

import pytest

from port_ocean.context.ocean import initialize_port_ocean_context
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError


def _passthrough(function: object, kind: str | None = None) -> object:
    return function


try:
    mock_ocean_app = MagicMock()
    mock_ocean_app.config.integration.config = {
        "api_token": "plainApiKey_test",
        "api_url": "https://core-api.uk.plain.com/graphql/v1",
    }
    mock_ocean_app.config.integration.identifier = "plain"
    mock_ocean_app.config.client_timeout = 30
    mock_ocean_app.config.event_listener.should_resync = True
    # No Redis in unit tests: the rate limit wrapper uses the local limiter.
    mock_ocean_app.centralized_rate_limiter = None
    mock_ocean_app.integration.on_resync.side_effect = _passthrough
    mock_ocean_app.integration.on_start.side_effect = _passthrough
    mock_ocean_app.integration.on_probe.side_effect = _passthrough
    initialize_port_ocean_context(mock_ocean_app)
except PortOceanContextAlreadyInitializedError:
    pass


@pytest.fixture(autouse=True)
def _clear_workspace_cache() -> Iterator[None]:
    from plain.client import _WORKSPACE_CACHE

    _WORKSPACE_CACHE.clear()
    yield
    _WORKSPACE_CACHE.clear()
