import hashlib
import hmac
import json
from collections.abc import AsyncIterator, Callable
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from port_ocean.core.handlers.webhook.webhook_event import (
    WebhookEvent,
    WebhookRequestAdapter,
)

from jfrog.clients.http.jfrog_client import JFrogClient
from jfrog.config.port_app_config import JFrogPortAppConfig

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
    # The real paging logic, over the mocked send_api_request.
    client.send_paginated_request = (
        lambda *args, **kwargs: JFrogClient.send_paginated_request(
            client, *args, **kwargs
        )
    )
    return client


async def collect(gen: AsyncIterator[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    return [item async for batch in gen for item in batch]


WEBHOOK_SECRET = "s3cret"  # matches tests/conftest.py


def webhook_event(
    payload: dict[str, Any], signature: str | None = "auto"
) -> WebhookEvent:
    """A delivery as JFrog sends it, signed with the test secret."""
    body = json.dumps(payload).encode()
    if signature == "auto":
        signature = hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    headers = {"x-jfrog-event-auth": signature} if signature else {}
    return WebhookEvent(
        trace_id="t",
        payload=payload,
        headers=headers,
        original_request=WebhookRequestAdapter(raw_body=body, headers=headers),
    )


def resource_config(kind: str, selector: dict[str, Any] | None = None) -> Any:
    """The resource config Port would send for ``kind``."""
    config = JFrogPortAppConfig.parse_obj(
        {
            "resources": [
                {
                    "kind": kind,
                    "selector": {"query": "true", **(selector or {})},
                    "port": {
                        "entity": {"mappings": {"identifier": ".x", "blueprint": '"b"'}}
                    },
                }
            ]
        }
    )
    return config.resources[0]
