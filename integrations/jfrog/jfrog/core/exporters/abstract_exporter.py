import asyncio
from abc import ABC, abstractmethod
from typing import Any, ClassVar

from loguru import logger
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM
from pydantic import BaseModel, Field

from jfrog.core.exporters.abstract_enricher import AbstractEnricher


class BaseOptions(BaseModel):
    # Names from the exporter's `enrichers`, taken from the selector.
    enrichments: list[str] = Field(default_factory=list)


class AbstractExporter[ClientT](ABC):
    """Fetches one kind. Kind exporters implement the base fetch
    (``_get_resources``, and ``_get_resource`` where a live event needs one
    item); ``get_resources`` / ``get_resource`` add the selected enrichments,
    so live-event entities match resync entities."""

    enrichers: ClassVar[dict[str, type[AbstractEnricher[Any]]]] = {}

    def __init__(self, client: ClientT) -> None:
        self.client = client

    async def get_resource(self, options: Any) -> RAW_ITEM | None:
        item = await self._get_resource(options)
        if item is None:
            return None
        return (await self._enrich([item], options.enrichments))[0]

    async def get_resources(self, options: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        async for batch in self._get_resources(options):
            yield await self._enrich(batch, options.enrichments)

    async def _get_resource(self, options: Any) -> RAW_ITEM | None:
        """One item, or None when it no longer exists."""
        raise NotImplementedError(f"{type(self).__name__} has no single-item fetch")

    @abstractmethod
    def _get_resources(self, options: Any) -> ASYNC_GENERATOR_RESYNC_TYPE: ...

    async def _enrich(self, batch: list[RAW_ITEM], names: list[str]) -> list[RAW_ITEM]:
        """Run the selected enrichers concurrently and merge their fields.
        A failing enricher is logged and leaves its field out; the batch and
        the other enrichers carry on."""
        if not batch or not names:
            return batch
        selected: list[tuple[str, AbstractEnricher[Any]]] = []
        for name in dict.fromkeys(names):
            enricher_class = self.enrichers.get(name)
            if enricher_class is None:
                logger.warning(f"{type(self).__name__} has no enrichment {name!r}")
                continue
            selected.append((name, enricher_class(self.client)))

        results = await asyncio.gather(
            *(enricher.enrich(batch) for _, enricher in selected),
            return_exceptions=True,
        )
        for (name, enricher), result in zip(selected, results):
            if isinstance(result, BaseException):
                if not isinstance(result, Exception):
                    raise result
                logger.warning(f"Enrichment {name!r} failed, skipping it: {result}")
                continue
            for item, fields in zip(batch, result):
                for key, value in fields.items():
                    item[f"__{key}" if enricher.namespaced else key] = value
        return batch
