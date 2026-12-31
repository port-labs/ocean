from typing import Any, ClassVar

import pytest
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from jfrog.core.exporters.abstract_enricher import AbstractEnricher
from jfrog.core.exporters.abstract_exporter import AbstractExporter, BaseOptions
from tests.helpers import collect


class TeamsEnricher(AbstractEnricher[Any]):
    async def enrich(self, items: list[RAW_ITEM]) -> list[dict[str, Any]]:
        return [{"teams": [item["id"]]} for item in items]


class DetailsEnricher(AbstractEnricher[Any]):
    namespaced = False

    async def enrich(self, items: list[RAW_ITEM]) -> list[dict[str, Any]]:
        return [{"detail": True} for _ in items]


class FailingEnricher(AbstractEnricher[Any]):
    async def enrich(self, items: list[RAW_ITEM]) -> list[dict[str, Any]]:
        raise RuntimeError("boom")


class ItemExporter(AbstractExporter[Any]):
    enrichers: ClassVar[dict[str, type[AbstractEnricher[Any]]]] = {
        "teams": TeamsEnricher,
        "details": DetailsEnricher,
        "failing": FailingEnricher,
    }

    async def _get_resources(self, options: BaseOptions) -> ASYNC_GENERATOR_RESYNC_TYPE:
        yield [{"id": 1}, {"id": 2}]

    async def _get_resource(self, options: BaseOptions) -> RAW_ITEM | None:
        return {"id": 1}


async def test_no_enrichment_by_default() -> None:
    items = await collect(ItemExporter(None).get_resources(BaseOptions()))
    assert items == [{"id": 1}, {"id": 2}]


async def test_selected_enrichers_are_merged() -> None:
    items = await collect(
        ItemExporter(None).get_resources(BaseOptions(enrichments=["teams", "details"]))
    )
    # Fields we define are namespaced; vendor fields merge as-is.
    assert items == [
        {"id": 1, "__teams": [1], "detail": True},
        {"id": 2, "__teams": [2], "detail": True},
    ]


async def test_a_failing_enricher_leaves_the_others() -> None:
    items = await collect(
        ItemExporter(None).get_resources(BaseOptions(enrichments=["failing", "teams"]))
    )
    assert items == [{"id": 1, "__teams": [1]}, {"id": 2, "__teams": [2]}]


async def test_unknown_enrichment_is_skipped() -> None:
    items = await collect(
        ItemExporter(None).get_resources(BaseOptions(enrichments=["nope"]))
    )
    assert items == [{"id": 1}, {"id": 2}]


async def test_get_resource_is_enriched_like_resync() -> None:
    item = await ItemExporter(None).get_resource(BaseOptions(enrichments=["teams"]))
    assert item == {"id": 1, "__teams": [1]}


async def test_get_resource_is_optional() -> None:
    class ListOnly(AbstractExporter[Any]):
        async def _get_resources(
            self, options: BaseOptions
        ) -> ASYNC_GENERATOR_RESYNC_TYPE:
            yield []

    with pytest.raises(NotImplementedError):
        await ListOnly(None).get_resource(BaseOptions())
