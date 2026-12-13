from pydantic import BaseModel

from azure_integration.copilot_studio.helpers.types import UniqueList


class ListEnvironmentsOptions(BaseModel):
    environment_urls: UniqueList[str]
    """Dataverse URLs from config; empty means nothing is synced."""


class SingleEnvironmentOptions(BaseModel):
    environment_url: str
