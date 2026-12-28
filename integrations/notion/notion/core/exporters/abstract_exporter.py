from abc import ABC, abstractmethod
from typing import Any, Generic, TypeVar

from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM
from pydantic.v1 import BaseModel

from notion.clients.http.notion_client import NotionClient

ClientT = TypeVar("ClientT", bound=NotionClient)


class BaseOptions(BaseModel):
    """Options every exporter accepts. Built from the selector by the registry."""


class AbstractExporter(ABC, Generic[ClientT]):
    """Fetches one kind. Exporters get their client and never build one."""

    def __init__(self, client: ClientT) -> None:
        self.client = client

    async def get_resource(self, options: Any) -> RAW_ITEM:
        """One object, or ``{}`` when it's gone or not shared with the integration."""
        return await self._get_resource(options)

    async def get_resources(self, options: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        async for batch in self._get_resources(options):
            yield batch

    @abstractmethod
    async def _get_resource(self, options: Any) -> RAW_ITEM: ...

    @abstractmethod
    def _get_resources(self, options: Any) -> ASYNC_GENERATOR_RESYNC_TYPE: ...
