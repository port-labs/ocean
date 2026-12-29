import pytest

from litellm.clients.client_factory import create_litellm_client
from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.helpers.exceptions import LitellmConfigError


def test_factory_reuses_the_client() -> None:
    first = create_litellm_client()
    second = create_litellm_client()

    assert first is second
    assert isinstance(first, LiteLLMClient)
    assert first.base_url == "http://litellm.test"


def test_factory_requires_a_token(monkeypatch: pytest.MonkeyPatch) -> None:
    from port_ocean.context.ocean import ocean

    monkeypatch.setitem(ocean.integration_config, "litellm_access_token", " ")

    with pytest.raises(LitellmConfigError, match="litellmAccessToken"):
        create_litellm_client()


def test_factory_requires_a_host(monkeypatch: pytest.MonkeyPatch) -> None:
    from port_ocean.context.ocean import ocean

    monkeypatch.setitem(ocean.integration_config, "litellm_host_url", "")

    with pytest.raises(LitellmConfigError, match="litellmHostUrl"):
        create_litellm_client()
