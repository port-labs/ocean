from abc import ABC, abstractmethod
from typing import Any, Generic, TypeVar

from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

ClientT = TypeVar("ClientT")


class AbstractExporter(ABC, Generic[ClientT]):
    """Fetches one kind. Exporters receive their client and never build one."""

    def __init__(self, client: ClientT) -> None:
        self.client = client

    @abstractmethod
    async def get_resource(self, options: Any) -> RAW_ITEM: ...

    @abstractmethod
    def get_resources(self, options: Any) -> ASYNC_GENERATOR_RESYNC_TYPE: ...
