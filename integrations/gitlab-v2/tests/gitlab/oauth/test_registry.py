from collections.abc import Generator
from unittest.mock import MagicMock, patch

import pytest

from gitlab.oauth.registry import _SCOPES, register_oauth_provider
from settings import GitlabConfig
from port_ocean.config.settings import VaultType
from port_ocean.identity_propagation.oauth_broker.providers import OAuth2Provider


@pytest.fixture(autouse=True)
def mock_settings() -> Generator[MagicMock, None, None]:
    """gitlab_token is required by the model, so every case has to supply one."""
    with patch("gitlab.oauth.registry.settings") as settings:
        settings.return_value = GitlabConfig(gitlab_token="token")
        yield settings


@pytest.fixture
def mock_ocean() -> Generator[MagicMock, None, None]:
    with patch("gitlab.oauth.registry.ocean") as ocean:
        ocean.config.identity_propagation.enabled = False
        ocean.config.identity_propagation.vault.type = VaultType.aws_secrets_manager
        ocean.config.integration.type = "gitlab-v2"
        ocean.register_oauth_provider = MagicMock()
        yield ocean


def test_register_is_noop_without_identity_oauth(mock_ocean: MagicMock) -> None:
    register_oauth_provider()

    mock_ocean.register_oauth_provider.assert_not_called()


def test_register_warns_when_ip_enabled_but_identity_oauth_missing(
    mock_ocean: MagicMock,
) -> None:
    mock_ocean.config.identity_propagation.enabled = True

    with patch("gitlab.oauth.registry.logger") as logger:
        register_oauth_provider()

    logger.warning.assert_called_once()
    assert "identityOauthClientId" in logger.warning.call_args.args[0]
    mock_ocean.register_oauth_provider.assert_not_called()


def test_register_is_noop_in_saas(mock_ocean: MagicMock) -> None:
    mock_ocean.config.identity_propagation.enabled = True
    mock_ocean.config.identity_propagation.vault.type = VaultType.port
    with patch("gitlab.oauth.registry.logger") as logger:
        register_oauth_provider()

    logger.info.assert_called_once()
    logger.warning.assert_not_called()
    mock_ocean.register_oauth_provider.assert_not_called()


def test_register_builds_gitlab_provider(
    mock_ocean: MagicMock, mock_settings: MagicMock
) -> None:
    mock_settings.return_value = GitlabConfig(
        gitlab_token="token",
        gitlab_host="https://gitlab.example.com",
        identity_oauth_client_id="cid",
        identity_oauth_client_secret="csecret",
    )

    register_oauth_provider()

    mock_ocean.register_oauth_provider.assert_called_once()
    provider = mock_ocean.register_oauth_provider.call_args.args[0]
    assert isinstance(provider, OAuth2Provider)
    assert provider.target == "gitlab-v2"
    assert provider._authorize_url == "https://gitlab.example.com/oauth/authorize"
    assert provider._token_url == "https://gitlab.example.com/oauth/token"
    assert provider._client_id == "cid"
    assert provider._client_secret == "csecret"
    assert provider._scopes == _SCOPES


def test_register_defaults_to_gitlab_com_host(
    mock_ocean: MagicMock, mock_settings: MagicMock
) -> None:
    mock_settings.return_value = GitlabConfig(
        gitlab_token="token",
        identity_oauth_client_id="cid",
        identity_oauth_client_secret="csecret",
    )

    register_oauth_provider()

    provider = mock_ocean.register_oauth_provider.call_args.args[0]
    assert provider._authorize_url == "https://gitlab.com/oauth/authorize"
    assert provider._token_url == "https://gitlab.com/oauth/token"
