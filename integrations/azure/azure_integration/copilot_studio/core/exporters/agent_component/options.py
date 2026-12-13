from pydantic import BaseModel

from azure_integration.copilot_studio.helpers.types import UniqueList


class ListAgentComponentsOptions(BaseModel):
    environment_urls: UniqueList[str]
    """Dataverse URLs from config; empty means nothing is synced."""
    component_types: UniqueList[int] = []
    """Dataverse `componenttype` values to keep; empty means every type."""


class SingleAgentComponentOptions(BaseModel):
    environment_url: str
    component_id: str
