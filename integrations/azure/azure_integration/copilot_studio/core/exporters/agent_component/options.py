from pydantic import BaseModel

from port_ocean.utils.pydantic_types import UniqueList


class ListAgentComponentsOptions(BaseModel):
    environment_urls: UniqueList[str]
    """Dataverse URLs from config; empty means nothing is synced."""
    component_types: UniqueList[int] = []
    """Dataverse `componenttype` values to keep; empty means every type."""


class SingleAgentComponentOptions(BaseModel):
    environment_url: str
    component_id: str
