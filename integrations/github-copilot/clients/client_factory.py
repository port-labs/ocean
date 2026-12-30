from typing import Any
from port_ocean.context.ocean import ocean
from .github_client import GitHubClient

_github_client: GitHubClient | None = None


def create_github_client() -> GitHubClient:
    global _github_client
    if _github_client is not None:
        return _github_client

    integration_config: dict[str, Any] = ocean.integration_config
    _github_client = GitHubClient(
        integration_config["github_host"],
        integration_config["github_token"],
        integration_config.get("github_enterprise_name"),
        integration_config.get("github_organization"),
    )
    return _github_client
