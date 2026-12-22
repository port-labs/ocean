from typing import Any
from pydantic.v1 import BaseModel


class SubscriptionIds(BaseModel):
    subscription_ids: list[str]


class AzureAPIOptions(BaseModel):
    api_version: str


class ResourceGraphExporterOptions(AzureAPIOptions):
    query: str
    subscriptions: list[dict[str, Any]]


class SubscriptionExporterOptions(AzureAPIOptions): ...
