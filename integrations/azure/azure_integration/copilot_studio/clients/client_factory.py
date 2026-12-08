from port_ocean.context.ocean import ocean

from azure_integration.copilot_studio.clients.auth.token_provider import (
    AzureTokenProvider,
)
from azure_integration.copilot_studio.clients.http.base_client import (
    CopilotStudioHttpClient,
)
from azure_integration.copilot_studio.helpers.constants import (
    DATAVERSE_API_PATH,
    DEFAULT_PAGE_SIZE,
    DEFAULT_POWER_PLATFORM_API_HOST,
    POWER_PLATFORM_SCOPE,
)

_token_provider: AzureTokenProvider | None = None
_power_platform_client: CopilotStudioHttpClient | None = None
_dataverse_clients: dict[str, CopilotStudioHttpClient] = {}


def _get_token_provider() -> AzureTokenProvider:
    global _token_provider
    if _token_provider is None:
        _token_provider = AzureTokenProvider()
    return _token_provider


def _normalize_environment_url(environment_url: str) -> str:
    return environment_url.strip().rstrip("/").lower()


def get_power_platform_client() -> CopilotStudioHttpClient:
    global _power_platform_client
    if _power_platform_client is None:
        host = (
            ocean.integration_config.get("power_platform_api_host")
            or DEFAULT_POWER_PLATFORM_API_HOST
        )
        _power_platform_client = CopilotStudioHttpClient(
            base_url=host,
            scope=POWER_PLATFORM_SCOPE,
            token_provider=_get_token_provider(),
        )
    return _power_platform_client


def get_dataverse_client(environment_url: str) -> CopilotStudioHttpClient:
    """One client per Dataverse environment; each needs its own token scope."""
    env_url = _normalize_environment_url(environment_url)
    client = _dataverse_clients.get(env_url)
    if client is None:
        client = CopilotStudioHttpClient(
            base_url=f"{env_url}{DATAVERSE_API_PATH}",
            scope=f"{env_url}/.default",
            token_provider=_get_token_provider(),
            default_headers={
                "OData-MaxVersion": "4.0",
                "OData-Version": "4.0",
                "Prefer": f"odata.maxpagesize={DEFAULT_PAGE_SIZE}",
            },
        )
        _dataverse_clients[env_url] = client
    return client


def get_configured_environment_urls() -> list[str]:
    """Environment URLs from config; empty means discover them via the Power Platform API."""
    urls = ocean.integration_config.get("copilot_studio_environment_urls") or []
    return [_normalize_environment_url(url) for url in urls if url]


async def clear_client_cache() -> None:
    """Close the credential on shutdown. HTTP goes through Ocean's shared client, which Ocean closes."""
    global _token_provider, _power_platform_client
    if _token_provider is not None:
        await _token_provider.close()
    _token_provider = None
    _power_platform_client = None
    _dataverse_clients.clear()
