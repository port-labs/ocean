from collections.abc import AsyncIterator
from unittest.mock import MagicMock, patch

from port_ocean.core.ocean_types import RAW_ITEM

from litellm.core.exporters.abstract_exporter import AbstractExporter, BaseOptions
from litellm.core.registry import KindSpec
from litellm.core.resync import incremental_resync_kind, resync_kind


class _RecordingExporter(AbstractExporter[object]):
    def __init__(self, client: object) -> None:
        super().__init__(client)
        self.client = client

    async def _get_resource(self, options: BaseOptions) -> RAW_ITEM:
        return {"id": "one"}

    async def _get_resources(
        self, options: BaseOptions
    ) -> AsyncIterator[list[RAW_ITEM]]:
        yield [{"id": "one"}]


async def test_unknown_kind_yields_nothing() -> None:
    batches = [batch async for batch in resync_kind("not-a-kind", MagicMock())]

    assert batches == []


async def test_registered_kind_uses_the_exporter() -> None:
    spec = KindSpec(
        exporter=_RecordingExporter,
        build_options=lambda resource_config: BaseOptions(),
    )
    with (
        patch("litellm.core.resync.resolve_spec", return_value=spec),
        patch("litellm.core.resync.create_client", return_value=object()),
    ):
        batches = [batch async for batch in resync_kind("agent", MagicMock())]

    assert batches == [[{"id": "one"}]]


async def test_disabled_kind_yields_nothing() -> None:
    spec = KindSpec(
        exporter=_RecordingExporter,
        build_options=lambda resource_config: BaseOptions(),
        enabled_when=lambda: False,
    )
    with patch("litellm.core.resync.resolve_spec", return_value=spec):
        batches = [batch async for batch in resync_kind("agent", MagicMock())]

    assert batches == []


async def test_incremental_skips_kinds_that_are_full_resync_only() -> None:
    spec = KindSpec(
        exporter=_RecordingExporter,
        build_options=lambda resource_config: BaseOptions(),
        incremental=False,
    )
    with patch("litellm.core.resync.resolve_spec", return_value=spec):
        batches = [
            batch async for batch in incremental_resync_kind("agent", MagicMock())
        ]

    assert batches == []
