from collections.abc import AsyncIterator
from unittest.mock import MagicMock, patch

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.core.exporters.abstract_exporter import AbstractExporter, BaseOptions
from litellm.core.registry import KindSpec, resolve_spec
from litellm.core.resync import resync_kind


class _RecordingExporter(AbstractExporter[object]):
    async def _get_resource(self, options: BaseOptions) -> RAW_ITEM:
        return {"id": "one"}

    async def _get_resources(
        self, options: BaseOptions
    ) -> AsyncIterator[list[RAW_ITEM]]:
        yield [{"id": "one"}]


def test_unknown_kind_has_no_spec() -> None:
    assert resolve_spec("not-a-kind") is None


async def test_unknown_kind_yields_nothing() -> None:
    batches = [batch async for batch in resync_kind("agent", MagicMock())]

    assert batches == []


async def test_registered_kind_uses_the_exporter() -> None:
    spec = KindSpec(
        exporter=_RecordingExporter,
        build_options=lambda resource_config: BaseOptions(),
    )
    with (
        patch("litellm.core.resync.resolve_spec", return_value=spec),
        patch("litellm.core.resync.create_litellm_client", return_value=object()),
    ):
        batches = [batch async for batch in resync_kind("agent", MagicMock())]

    assert batches == [[{"id": "one"}]]
