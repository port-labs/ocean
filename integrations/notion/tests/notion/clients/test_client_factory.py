import pytest

from notion.clients import client_factory
from notion.clients.client_factory import create_notion_client
from notion.helpers.exceptions import MissingIntegrationCredentialError
from tests.conftest import TEST_INTEGRATION_CONFIG


def test_builds_one_cached_client() -> None:
    client = create_notion_client()
    assert client is create_notion_client()
    assert client.base_url == "https://api.notion.test/v1"


def test_missing_token_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(TEST_INTEGRATION_CONFIG, "notion_token", None)
    client_factory._clients.clear()
    with pytest.raises(MissingIntegrationCredentialError, match="notionToken"):
        create_notion_client()
