from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from port_ocean.cache.memory import InMemoryCacheProvider
from port_ocean.context.ocean import initialize_port_ocean_context, ocean
from port_ocean.exceptions.context import PortOceanContextAlreadyInitializedError

TEST_INTEGRATION_CONFIG: dict[str, Any] = {
    "notion_token": "ntn_test_token",
    "notion_base_url": "https://api.notion.test/v1",
    "notion_webhook_verification_token": None,
}


@pytest.fixture(autouse=True)
def mock_ocean_context() -> None:
    try:
        app = MagicMock()
        app.config.integration.config = TEST_INTEGRATION_CONFIG
        # A MagicMock here would read as "installed through OAuth".
        app.config.oauth_access_token_file_path = None
        app.integration_router = MagicMock()
        app.port_client = MagicMock()
        app.base_url = "https://baseurl.test"
        app.is_saas = MagicMock(return_value=False)
        initialize_port_ocean_context(app)
    except PortOceanContextAlreadyInitializedError:
        pass


@pytest.fixture(autouse=True)
def cache_provider(mock_ocean_context: None) -> InMemoryCacheProvider:
    """A fresh per-resync cache for every test, as Ocean clears it per resync."""
    provider = InMemoryCacheProvider()
    ocean.app.cache_provider = provider
    return provider


@pytest.fixture(autouse=True)
def reset_client_cache() -> Generator[None, None, None]:
    from notion.clients import client_factory

    client_factory._clients.clear()
    yield
    client_factory._clients.clear()


@pytest.fixture
def webhook_token() -> Generator[str, None, None]:
    """Turn on signature verification for one test."""
    TEST_INTEGRATION_CONFIG["notion_webhook_verification_token"] = "test-verify-token"
    yield "test-verify-token"
    TEST_INTEGRATION_CONFIG["notion_webhook_verification_token"] = None


@pytest.fixture
def mock_client() -> MagicMock:
    client = MagicMock()
    client.send_api_request = MagicMock()
    client.send_paginated_request = MagicMock()
    return client


@pytest.fixture(autouse=True)
def forget_verification_token() -> Generator[None, None, None]:
    from notion.webhook.verification_token import forget_captured_token

    forget_captured_token()
    yield
    forget_captured_token()
