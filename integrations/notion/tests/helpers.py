from collections.abc import AsyncGenerator, AsyncIterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock


class FakeNotion:
    """Stands in for NotionClient: answers by endpoint and records every call."""

    def __init__(
        self,
        paginated: dict[str, list[list[dict[str, Any]]]] | None = None,
        single: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self.paginated = paginated or {}
        self.single = single or {}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def send_paginated_request(
        self, endpoint: str, **kwargs: Any
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        self.calls.append((endpoint, kwargs))
        # "comments?block_id=<id>" answers for that block only.
        block_id = (kwargs.get("params") or {}).get("block_id")
        key = f"{endpoint}?block_id={block_id}"
        for batch in self.paginated.get(key, self.paginated.get(endpoint, [])):
            yield batch

    async def send_api_request(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        self.calls.append((endpoint, kwargs))
        return dict(self.single.get(endpoint, {}))


def as_client(fake: FakeNotion) -> MagicMock:
    client = MagicMock()
    client.send_paginated_request = fake.send_paginated_request
    client.send_api_request = AsyncMock(side_effect=fake.send_api_request)
    return client


async def collect(generator: AsyncIterator[list[dict[Any, Any]]]) -> list[Any]:
    return [batch async for batch in generator]
