from typing import Any
from unittest.mock import MagicMock, patch

from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE, RAW_ITEM

from copilot_studio.core import resync
from copilot_studio.core.exporters.abstract_exporter import AbstractExporter
from copilot_studio.core.registry import KindSpec


class FakeExporter(AbstractExporter[Any]):
    async def get_resource(self, options: Any) -> RAW_ITEM:
        return {"id": options}

    async def get_resources(self, options: Any) -> ASYNC_GENERATOR_RESYNC_TYPE:
        yield [{"id": options, "client": self.client}]
        yield []


def _spec(**overrides: Any) -> KindSpec:
    return KindSpec(
        exporter=FakeExporter,
        build_options=lambda _config: "opts",
        get_client=lambda: "client",
        **overrides,
    )


async def _collect(gen: ASYNC_GENERATOR_RESYNC_TYPE) -> list[Any]:
    return [batch async for batch in gen]


async def test_resync_unknown_kind_yields_nothing() -> None:
    with patch.object(resync, "resolve_spec", return_value=None):
        assert await _collect(resync.resync_kind("nope", MagicMock())) == []


async def test_resync_runs_exporter_with_client_and_skips_empty_batches() -> None:
    with patch.object(resync, "resolve_spec", return_value=_spec()):
        batches = await _collect(resync.resync_kind("kind", MagicMock()))
    assert batches == [[{"id": "opts", "client": "client"}]]


async def test_resync_skips_disabled_kind() -> None:
    spec = _spec(enabled_when=lambda: False)
    with patch.object(resync, "resolve_spec", return_value=spec):
        assert await _collect(resync.resync_kind("kind", MagicMock())) == []


async def test_incremental_skips_non_incremental_kind() -> None:
    with patch.object(resync, "resolve_spec", return_value=_spec()):
        assert await _collect(resync.incremental_resync_kind("kind", MagicMock())) == []


async def test_incremental_runs_incremental_kind() -> None:
    spec = _spec(incremental=True)
    with patch.object(resync, "resolve_spec", return_value=spec):
        batches = await _collect(resync.incremental_resync_kind("kind", MagicMock()))
    assert batches == [[{"id": "opts", "client": "client"}]]
