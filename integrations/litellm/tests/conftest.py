from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from port_ocean.context.ocean import initialize_port_ocean_context
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError

TEST_INTEGRATION_CONFIG: dict[str, Any] = {
    "litellm_host_url": "http://litellm.test",
    "litellm_access_token": "test-token",
}


@pytest.fixture(autouse=True)
def mock_ocean_context() -> None:
    try:
        app = MagicMock()
        app.config.integration.config = TEST_INTEGRATION_CONFIG
        app.integration_router = MagicMock()
        app.port_client = MagicMock()
        app.base_url = "https://baseurl.test"
        initialize_port_ocean_context(app)
    except PortOceanContextAlreadyInitializedError:
        pass


@pytest.fixture(autouse=True)
def reset_client_cache() -> Generator[None, None, None]:
    from litellm.clients.client_factory import create_litellm_client

    create_litellm_client.cache_clear()
    yield
    create_litellm_client.cache_clear()
