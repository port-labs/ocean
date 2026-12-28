from port_ocean.context.ocean import ocean

from notion.clients.http.notion_client import NotionClient
from notion.helpers.constants import DEFAULT_BASE_URL
from notion.helpers.exceptions import MissingIntegrationCredentialError

_clients: dict[str, NotionClient] = {}


def create_notion_client() -> NotionClient:
    """The one place a Notion client is built. Cached for the process."""
    if "http" not in _clients:
        config = ocean.integration_config
        token = config.get("notion_token")
        if not token:
            raise MissingIntegrationCredentialError(
                "notionToken is required: the internal integration secret from "
                "https://www.notion.so/profile/integrations"
            )
        _clients["http"] = NotionClient(
            base_url=config.get("notion_base_url") or DEFAULT_BASE_URL,
            token=token,
        )
    return _clients["http"]
