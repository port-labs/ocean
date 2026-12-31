from typing import Any
from unittest.mock import MagicMock, patch

from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from jfrog.core.exporters.abstract_exporter import AbstractExporter, BaseOptions
from jfrog.core.registry import KindSpec
from jfrog.core.resync import incremental_resync_kind, resync_kind
from tests.helpers import collect


class FakeExporter(AbstractExporter[Any]):
    async def _get_resources(self, options: BaseOptions) -> ASYNC_GENERATOR_RESYNC_TYPE:
        yield [{"client": self.client}]


def registry(**spec: Any) -> Any:
    return patch(
        "jfrog.core.resync.resolve_spec",
        lambda kind: (
            KindSpec(
                exporter=FakeExporter, build_options=lambda c: BaseOptions(), **spec
            )
            if kind == "fake"
            else None
        ),
    )


async def test_resync_runs_the_kind_exporter_with_the_factory_client() -> None:
    with registry(), patch("jfrog.core.resync.create_jfrog_client") as factory:
        items = await collect(resync_kind("fake", MagicMock()))
    assert items == [{"client": factory.return_value}]


async def test_unsupported_kind_yields_nothing() -> None:
    with registry():
        assert await collect(resync_kind("other", MagicMock())) == []


async def test_disabled_kind_yields_nothing() -> None:
    with registry(enabled_when=lambda: False):
        assert await collect(resync_kind("fake", MagicMock())) == []


async def test_incremental_resync_only_runs_incremental_kinds() -> None:
    with registry(), patch("jfrog.core.resync.create_jfrog_client"):
        assert await collect(incremental_resync_kind("fake", MagicMock())) == []
    with registry(incremental=True), patch("jfrog.core.resync.create_jfrog_client"):
        assert len(await collect(incremental_resync_kind("fake", MagicMock()))) == 1
