from enum import StrEnum

from port_ocean.context.ocean import ocean

from litellm.clients.auth.bearer_authenticator import BearerAuthenticator
from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.helpers.constants import PERMISSIONS_DOCS_URL
from litellm.helpers.exceptions import LitellmConfigError


class ClientType(StrEnum):
    HTTP = "http"


_clients: dict[ClientType, LiteLLMClient] = {}


def create_litellm_client() -> LiteLLMClient:
    if ClientType.HTTP not in _clients:
        config = ocean.integration_config
        token = config.get("litellm_access_token")
        host = config.get("litellm_host_url")
        if not isinstance(token, str) or not token.strip():
            raise LitellmConfigError(
                "litellmAccessToken is required. Set it to the LiteLLM proxy "
                "master key or a virtual key that can read the synced resources. "
                f"See {PERMISSIONS_DOCS_URL}."
            )
        if not isinstance(host, str) or not host.strip():
            raise LitellmConfigError(
                "litellmHostUrl is required. Set it to the LiteLLM proxy root, "
                "for example http://localhost:4000."
            )
        _clients[ClientType.HTTP] = LiteLLMClient(
            base_url=host.strip(),
            authenticator=BearerAuthenticator(token),
        )
    return _clients[ClientType.HTTP]


def create_client(client_type: ClientType) -> LiteLLMClient:
    if client_type is not ClientType.HTTP:
        raise LitellmConfigError(
            f"Unsupported LiteLLM client type: {client_type}. Only the HTTP client is available."
        )
    return create_litellm_client()
