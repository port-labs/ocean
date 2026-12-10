from pydantic import BaseModel


class ListAgentsOptions(BaseModel):
    environment_urls: list[str]
    """Dataverse URLs from config; empty means nothing is synced."""


class SingleAgentOptions(BaseModel):
    environment_url: str
    agent_id: str
