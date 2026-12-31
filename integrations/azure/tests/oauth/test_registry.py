from collections.abc import Generator
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

import pytest
from port_ocean.config.settings import VaultType

from azure_integration.oauth.registry import register_oauth_provider

_CONFIG = {
    "identity_oauth_tenant_id": "tenant-1",
    "identity_oauth_client_id": "cid",
    "identity_oauth_client_secret": "csecret",
}


@pytest.fixture
def mock_ocean() -> Generator[MagicMock, None, None]:
    with patch("azure_integration.oauth.registry.ocean") as ocean:
        ocean.integration_config = dict(_CONFIG)
        ocean.config.identity_propagation.enabled = True
        ocean.config.identity_propagation.vault.type = VaultType.aws_secrets_manager
        ocean.config.integration.type = "azure"
        yield ocean


def test_registers_a_tenant_scoped_entra_provider(mock_ocean: MagicMock) -> None:
    register_oauth_provider()

    provider = mock_ocean.register_oauth_provider.call_args.args[0]
    assert provider.target == "azure"
    url = urlsplit(provider.authorization_url("https://ocean/callback", "state"))
    assert f"{url.scheme}://{url.netloc}{url.path}" == (
        "https://login.microsoftonline.com/tenant-1/oauth2/v2.0/authorize"
    )
    assert parse_qs(url.query)["scope"] == [
        "https://api.powerplatform.com/CopilotStudio.Copilots.Invoke offline_access"
    ]
    assert (
        provider._token_url
        == "https://login.microsoftonline.com/tenant-1/oauth2/v2.0/token"
    )


@pytest.mark.parametrize(
    "setting,name",
    [
        ("identity_oauth_tenant_id", "identityOauthTenantId"),
        ("identity_oauth_client_id", "identityOauthClientId"),
        ("identity_oauth_client_secret", "identityOauthClientSecret"),
    ],
)
def test_warns_when_a_setting_is_missing(
    mock_ocean: MagicMock, setting: str, name: str
) -> None:
    del mock_ocean.integration_config[setting]

    with patch("azure_integration.oauth.registry.logger") as logger:
        register_oauth_provider()

    assert name in logger.warning.call_args.args[0]
    mock_ocean.register_oauth_provider.assert_not_called()


def test_noop_with_the_port_vault(mock_ocean: MagicMock) -> None:
    mock_ocean.config.identity_propagation.vault.type = VaultType.port

    register_oauth_provider()

    mock_ocean.register_oauth_provider.assert_not_called()
