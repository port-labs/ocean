import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any, ClassVar, Generic, TypeVar

from loguru import logger
from pydantic.v1 import BaseModel, Field

from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

ClientT = TypeVar("ClientT")


class BaseOptions(BaseModel):
    enrichments: list[str] = Field(default_factory=list)


class AbstractEnricher(ABC, Generic[ClientT]):
    namespaced: ClassVar[bool] = True

    def __init__(self, client: ClientT) -> None:
        self.client = client

    @abstractmethod
    async def enrich(self, items: list[RAW_ITEM]) -> list[dict[str, Any]]: ...


class AbstractExporter(ABC, Generic[ClientT]):
    enrichers: ClassVar[dict[str, type[AbstractEnricher[Any]]]] = {}

    def __init__(self, client: ClientT) -> None:
        self.client = client

    async def get_resource(self, options: BaseOptions) -> RAW_ITEM:
        item = await self._get_resource(options)
        enriched = await self._enrich([item], options.enrichments)
        return enriched[0]

    async def get_resources(self, options: BaseOptions) -> ASYNC_GENERATOR_RESYNC_TYPE:
        async for batch in self._get_resources(options):
            yield await self._enrich(batch, options.enrichments)

    @abstractmethod
    async def _get_resource(self, options: BaseOptions) -> RAW_ITEM: ...

    @abstractmethod
    def _get_resources(self, options: BaseOptions) -> AsyncIterator[list[RAW_ITEM]]: ...

    async def _enrich(self, batch: list[RAW_ITEM], names: list[str]) -> list[RAW_ITEM]:
        selected: list[tuple[str, AbstractEnricher[ClientT]]] = []
        for name in names:
            enricher_type = self.enrichers.get(name)
            if enricher_type is None:
                logger.warning("Unknown enrichment '{}', skipping", name)
                continue
            selected.append((name, enricher_type(self.client)))
        if not selected:
            return batch

        async def _run(
            name: str, enricher: AbstractEnricher[ClientT]
        ) -> tuple[str, list[dict[str, Any]] | None]:
            try:
                return name, await enricher.enrich(batch)
            except Exception:
                logger.exception("Enrichment '{}' failed; continuing without it", name)
                return name, None

        results = await asyncio.gather(
            *(_run(name, enricher) for name, enricher in selected)
        )
        enriched = [dict(item) for item in batch]
        for name, fields in results:
            if fields is None:
                continue
            enricher_type = self.enrichers[name]
            for item, extra in zip(enriched, fields, strict=True):
                if not extra:
                    continue
                if enricher_type.namespaced:
                    item[f"__{name}"] = extra
                else:
                    item.update(extra)
        return enriched
