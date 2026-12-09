from typing import TypedDict


class ListEnvironmentsOptions(TypedDict):
    environment_urls: list[str]
    """Dataverse URLs from config; empty means nothing is synced."""


class SingleEnvironmentOptions(TypedDict):
    environment_url: str
