from abc import ABC, abstractmethod
from typing import Any, ClassVar

from port_ocean.core.ocean_types import RAW_ITEM


class AbstractEnricher[ClientT](ABC):
    """An opt-in step that adds data needing extra API calls to a batch.

    ``namespaced`` enrichers add fields we define, merged as ``__<field>``;
    the others complete the vendor's own resource and merge as-is.
    """

    namespaced: ClassVar[bool] = True

    def __init__(self, client: ClientT) -> None:
        self.client = client

    @abstractmethod
    async def enrich(self, items: list[RAW_ITEM]) -> list[dict[str, Any]]:
        """The new fields of each item, in the order of ``items`` (``{}``
        for an item with nothing to add). Never mutates ``items``."""
