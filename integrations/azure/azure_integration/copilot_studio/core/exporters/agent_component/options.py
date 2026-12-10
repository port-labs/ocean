from pydantic import BaseModel


class ListAgentComponentsOptions(BaseModel):
    environment_urls: list[str]
    """Dataverse URLs from config; empty means nothing is synced."""
    component_types: list[int] = []
    """Dataverse `componenttype` values to keep; empty means every type."""


class SingleAgentComponentOptions(BaseModel):
    environment_url: str
    component_id: str
