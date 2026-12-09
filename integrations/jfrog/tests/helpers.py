from collections.abc import AsyncIterator, Callable
from typing import Any
from unittest.mock import AsyncMock, MagicMock

Responder = Callable[..., Any]


def mock_client(
    responses: dict[str, Any] | None = None,
    aql: Responder | None = None,
) -> MagicMock:
    """Client double. `responses` maps an endpoint to a JSON body (or a
    callable taking the request kwargs); `aql` answers AQL queries."""
    responses = responses or {}

    async def send_api_request(endpoint: str, **kwargs: Any) -> Any:
        body = responses.get(endpoint)
        return body(**kwargs) if callable(body) else body

    async def run_aql(query: str) -> list[dict[str, Any]]:
        return aql(query) if aql else []

    async def paginate_aql(query: str, page_size: int = 1000) -> Any:
        rows = aql(query) if aql else []
        for i in range(0, len(rows), page_size):
            yield rows[i : i + page_size]

    client = MagicMock()
    client.send_api_request = AsyncMock(side_effect=send_api_request)
    client.run_aql = AsyncMock(side_effect=run_aql)
    client.paginate_aql = paginate_aql
    return client


async def collect(gen: AsyncIterator[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    return [item async for batch in gen for item in batch]
