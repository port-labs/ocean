from typing import TypedDict


class ListEnvironmentsOptions(TypedDict):
    environment_urls: list[str]
    """Dataverse URLs from config; empty means discover through the Power Platform API."""


class SingleEnvironmentOptions(TypedDict):
    environment_url: str
