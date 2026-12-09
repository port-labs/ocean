from pydantic import BaseModel


class ListEnvironmentsOptions(BaseModel):
    environment_urls: list[str]
    """Dataverse URLs from config; empty means nothing is synced."""


class SingleEnvironmentOptions(BaseModel):
    environment_url: str
