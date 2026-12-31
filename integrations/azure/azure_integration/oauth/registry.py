from loguru import logger
from port_ocean.config.settings import VaultType
from port_ocean.context.ocean import ocean
from port_ocean.identity_propagation.oauth_broker.providers import OAuth2Provider

# Delegated permission of the Power Platform API. offline_access makes Entra ID issue a
# refresh token; without it the user signs in again roughly every hour.
_SCOPES = "https://api.powerplatform.com/CopilotStudio.Copilots.Invoke offline_access"
_REQUIRED_SETTINGS = {
    "identity_oauth_tenant_id": "identityOauthTenantId",
    "identity_oauth_client_id": "identityOauthClientId",
    "identity_oauth_client_secret": "identityOauthClientSecret",
}


def register_oauth_provider() -> None:
    """Register the Entra ID provider used to run Copilot Studio actions as the user.

    The integration has a single provider, so its token is only valid for Copilot Studio.
    """
    if ocean.config.identity_propagation.vault.type == VaultType.port:
        logger.info(
            "Identity propagation uses the Port vault; OAuth provider registration is handled externally"
        )
        return

    settings: dict[str, str] = {
        key: ocean.integration_config.get(key) or "" for key in _REQUIRED_SETTINGS
    }
    missing = [_REQUIRED_SETTINGS[key] for key, value in settings.items() if not value]
    if missing:
        if ocean.config.identity_propagation.enabled:
            logger.warning(
                f"Identity propagation is enabled but {', '.join(missing)} are missing "
                "from the integration config"
            )
        return

    base = f"https://login.microsoftonline.com/{settings['identity_oauth_tenant_id']}/oauth2/v2.0"
    ocean.register_oauth_provider(
        OAuth2Provider(
            target=ocean.config.integration.type,
            authorize_url=f"{base}/authorize",
            token_url=f"{base}/token",
            client_id=settings["identity_oauth_client_id"],
            client_secret=settings["identity_oauth_client_secret"],
            scopes=_SCOPES,
        )
    )
