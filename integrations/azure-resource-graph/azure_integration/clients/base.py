from typing import Any
from collections.abc import AsyncGenerator
from azure.core.credentials_async import AsyncTokenCredential
from pydantic.v1 import BaseModel, Field
from abc import ABC, abstractmethod


class AzureRequest(BaseModel):
    method: str = "GET"
    params: dict[str, Any] = Field(default_factory=dict, alias="params")
    endpoint: str = Field(..., alias="endpoint")
    json_body: dict[str, Any] = Field(default_factory=dict, alias="json_body")
    ignored_errors: list[dict[str, Any]] | None = None
    api_version: str = "2024-04-01"
    page_size: int = 100
    data_key: str = "data"

    class Config:
        extra = "forbid"


class AbstractAzureClient(ABC):
    """Abstract base for all Azure clients — REST, SDK, or hybrid."""

    def __init__(
        self,
        credential: AsyncTokenCredential,
        base_url: str,
        **kwargs: Any,
    ) -> None: ...

    @abstractmethod
    async def make_request(
        self,
        request: AzureRequest,
    ) -> dict[str, Any]:
        """
        Perform a single Azure API request.

        Implementations may interpret:
        - resource / method: REST endpoint (for ARM/management APIs)
        - query / subscriptions: Resource Graph queries
        - json_data: POST bodies for REST or other data operations
        """
        ...

    @abstractmethod
    def make_paginated_request(
        self,
        request: AzureRequest,
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        """
        Perform a paginated request, yielding batches of results.

        Implementations decide what pagination means:
        - For REST APIs: follow 'nextLink'
        - For Resource Graph: use skip_token
        """
        ...
