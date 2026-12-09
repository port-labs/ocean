from loguru import logger
from port_ocean.context.ocean import ocean

from jfrog.clients.client import JFrogClient
from jfrog.helpers.exceptions import JFrogConfigError
from jfrog.helpers.utils import resolve_host_url


class ClientFactory:
    """Singleton factory for the JFrog client."""

    _instances: dict[type, JFrogClient] = {}

    @classmethod
    def get_client(cls) -> JFrogClient:
        if JFrogClient not in cls._instances:
            config = ocean.integration_config
            base_url = resolve_host_url(config.get("jfrog_host_url"))
            token = config.get("jfrog_access_token")
            if not isinstance(token, str) or not token.strip():
                raise JFrogConfigError("jfrogAccessToken is required.")
            cls._instances[JFrogClient] = JFrogClient(base_url, token.strip())
            logger.info(f"Created JFrog client for {base_url}")
        return cls._instances[JFrogClient]

    @classmethod
    def clear(cls) -> None:
        cls._instances.clear()
