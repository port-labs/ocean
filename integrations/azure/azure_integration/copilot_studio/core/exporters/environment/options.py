from pydantic import BaseModel

from port_ocean.utils.pydantic_types import UniqueList


class ListEnvironmentsOptions(BaseModel):
    environment_urls: UniqueList[str]
    """Dataverse URLs from config; empty means nothing is synced."""


class SingleEnvironmentOptions(BaseModel):
    environment_url: str
