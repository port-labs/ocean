import pytest

from jfrog.clients import client_factory
from jfrog.clients.client_factory import create_jfrog_client
from jfrog.helpers.exceptions import JFrogConfigError
from tests.conftest import TEST_INTEGRATION_CONFIG


def test_client_is_built_once() -> None:
    client = create_jfrog_client()
    assert client is create_jfrog_client()
    assert client.base_url == "https://acme.jfrog.io"


def test_missing_token_is_a_config_error(monkeypatch: pytest.MonkeyPatch) -> None:
    client_factory._clients.clear()
    monkeypatch.setitem(TEST_INTEGRATION_CONFIG, "jfrog_access_token", " ")
    with pytest.raises(JFrogConfigError):
        create_jfrog_client()
