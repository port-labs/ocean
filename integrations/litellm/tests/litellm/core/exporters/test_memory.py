from typing import Any, cast

import pytest

from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.core.exporters.memory.exporter import (
    MEMORY_ENDPOINT,
    MEMORY_PAGE_SIZE,
    MemoryExporter,
)
from litellm.core.exporters.memory.options import ListMemoryOptions
from litellm.helpers.exceptions import LitellmResponseError


class _MemoryPages:
    def __init__(self, pages: list[Any]) -> None:
        self.pages = pages
        self.calls: list[tuple[str, dict[str, Any] | None]] = []

    async def send_api_request(
        self, endpoint: str, params: dict[str, Any] | None = None
    ) -> Any:
        self.calls.append((endpoint, params))
        return self.pages[len(self.calls) - 1]


def _row(index: int) -> dict[str, Any]:
    return {"memory_id": f"m{index}", "key": f"k{index}", "value": "secret note"}


async def _collect(
    client: _MemoryPages, options: ListMemoryOptions | None = None
) -> list[list[dict[str, Any]]]:
    exporter = MemoryExporter(cast(LiteLLMClient, client))
    return [
        batch async for batch in exporter.get_resources(options or ListMemoryOptions())
    ]


async def test_value_is_dropped_unless_requested() -> None:
    page = {"memories": [_row(1)], "total": 1}

    default = await _collect(_MemoryPages([page]))
    with_value = await _collect(
        _MemoryPages([page]), ListMemoryOptions(include_value=True)
    )

    assert default == [[{"memory_id": "m1", "key": "k1"}]]
    assert with_value == [[_row(1)]]


async def test_pages_until_a_short_page() -> None:
    first = [_row(i) for i in range(MEMORY_PAGE_SIZE)]
    client = _MemoryPages(
        [
            {"memories": first, "total": MEMORY_PAGE_SIZE + 1},
            {"memories": [_row(MEMORY_PAGE_SIZE)], "total": MEMORY_PAGE_SIZE + 1},
        ]
    )

    batches = await _collect(client)

    assert [len(batch) for batch in batches] == [MEMORY_PAGE_SIZE, 1]
    assert client.calls == [
        (MEMORY_ENDPOINT, {"page": 1, "page_size": MEMORY_PAGE_SIZE}),
        (MEMORY_ENDPOINT, {"page": 2, "page_size": MEMORY_PAGE_SIZE}),
    ]


async def test_missing_entries_fail_the_sync() -> None:
    client = _MemoryPages([{"memories": [_row(1)], "total": 2}])

    with pytest.raises(LitellmResponseError, match="reported 2 memory entries"):
        await _collect(client)


async def test_records_without_an_id_are_skipped_not_counted_missing() -> None:
    client = _MemoryPages([{"memories": [_row(1), {"key": "no id"}], "total": 2}])

    batches = await _collect(client)

    assert batches == [[{"memory_id": "m1", "key": "k1"}]]


async def test_a_repeated_full_page_fails_the_sync() -> None:
    full = {"memories": [_row(i) for i in range(MEMORY_PAGE_SIZE)], "total": 9999}
    client = _MemoryPages([full, full])

    with pytest.raises(LitellmResponseError, match="no new entries"):
        await _collect(client)


async def test_malformed_page_fails_the_sync() -> None:
    client = _MemoryPages([[_row(1)]])

    with pytest.raises(LitellmResponseError, match="memories and total"):
        await _collect(client)


async def test_unknown_fields_and_secret_metadata_keys_are_dropped() -> None:
    row = {
        "memory_id": "m1",
        "key": "runbook",
        "value": "note",
        "metadata": {"source": "slack", "api_key": "sk-live"},
        "brand_new_field": "secret",
    }

    batches = await _collect(_MemoryPages([{"memories": [row], "total": 1}]))

    assert batches == [
        [{"memory_id": "m1", "key": "runbook", "metadata": {"source": "slack"}}]
    ]
