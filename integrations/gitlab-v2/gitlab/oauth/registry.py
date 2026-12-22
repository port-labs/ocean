from loguru import logger

from port_ocean.config.settings import VaultType
from port_ocean.context.ocean import ocean
from port_ocean.identity_propagation.oauth_broker.providers import OAuth2Provider
from settings import settings

# `api` lets the token call the GitLab API as the authorizing user.
# GitLab issues a refresh token on the authorization-code grant without an extra scope.
_SCOPES = "api"


def register_oauth_provider() -> None:
    """Register this integration's identity-propagation OAuth provider.

    No-op in SaaS mode (vault.type=port) where provider registration is handled externally,
    and when identity OAuth client credentials are absent.
    """
    if ocean.config.identity_propagation.vault.type == VaultType.port:
        logger.info(
            "Identity propagation enabled; OAuth provider registration is handled externally"
        )
        return

    config = settings()
    client_id = config.identity_oauth_client_id
    client_secret = config.identity_oauth_client_secret

    if not client_id or not client_secret:
        if ocean.config.identity_propagation.enabled:
            logger.warning(
                "Identity propagation is enabled but identityOauthClientId/"
                "identityOauthClientSecret are missing from the integration config"
            )
        return

    host = config.gitlab_host

    ocean.register_oauth_provider(
        OAuth2Provider(
            target=ocean.config.integration.type,
            authorize_url=f"{host}/oauth/authorize",
            token_url=f"{host}/oauth/token",
            client_id=client_id,
            client_secret=client_secret,
            scopes=_SCOPES,
        )
    )
