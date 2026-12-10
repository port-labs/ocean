from enum import StrEnum

from loguru import logger
from port_ocean.context.ocean import ocean

from jfrog.clients.http.jfrog_client import JFrogClient
from jfrog.helpers.exceptions import JFrogConfigError
from jfrog.helpers.utils import resolve_host_url


class ClientType(StrEnum):
    HTTP = "http"


# Module level so tests can clear it.
_clients: dict[ClientType, JFrogClient] = {}


def create_jfrog_client(client_type: ClientType = ClientType.HTTP) -> JFrogClient:
    """The JFrog client, built once from the integration config."""
    if client_type not in _clients:
        config = ocean.integration_config
        base_url = resolve_host_url(config.get("jfrog_host_url"))
        token = config.get("jfrog_access_token")
        if not isinstance(token, str) or not token.strip():
            raise JFrogConfigError("jfrogAccessToken is required.")
        _clients[client_type] = JFrogClient(base_url, token.strip())
        logger.info(f"Created JFrog client for {base_url}")
    return _clients[client_type]
