from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Generic, TypeVar

from pydantic import BaseModel

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.clients.http.litellm_client import LiteLLMClient


class BaseOptions(BaseModel):
    """Options a kind reads from its resource config."""


OptionsT = TypeVar("OptionsT", bound=BaseOptions)


class AbstractExporter(ABC, Generic[OptionsT]):
    def __init__(self, client: LiteLLMClient) -> None:
        self.client = client

    @abstractmethod
    def get_resources(self, options: OptionsT) -> AsyncIterator[list[RAW_ITEM]]:
        """Yield the kind's items one batch at a time."""
