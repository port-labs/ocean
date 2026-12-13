from pydantic import BaseModel

from azure_integration.copilot_studio.helpers.types import UniqueList


class ListAgentsOptions(BaseModel):
    environment_urls: UniqueList[str]
    """Dataverse URLs from config; empty means nothing is synced."""


class SingleAgentOptions(BaseModel):
    environment_url: str
    agent_id: str
