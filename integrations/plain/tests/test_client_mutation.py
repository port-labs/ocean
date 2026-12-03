import json
from typing import Any
from unittest.mock import MagicMock, patch

import httpx
import pytest

from plain.exceptions import PlainGraphQLError, PlainMutationError

API_URL = "https://core-api.uk.plain.com/graphql/v1"


def _client(handler: Any) -> Any:
    mock_ocean = MagicMock()
    mock_ocean.integration_config = {
        "api_token": "plainApiKey_test",
        "api_url": API_URL,
    }
    mock_ocean.config.integration.identifier = "plain"
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with patch("plain.client.ocean", mock_ocean):
        from plain.client import PlainClient

        return PlainClient(http_client=http_client)


@pytest.mark.asyncio
async def test_execute_mutation_sends_input_and_is_not_retryable() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        seen["retryable"] = request.extensions.get("retryable")
        return httpx.Response(
            200, json={"data": {"markThreadAsDone": {"thread": {"id": "th_1"}}}}
        )

    client = _client(handler)
    result = await client.execute_mutation(
        "mutation M($input: X!) { markThreadAsDone(input: $input) { thread { id } } }",
        {"threadId": "th_1"},
        "M",
        "markThreadAsDone",
    )
    assert result == {"thread": {"id": "th_1"}}
    assert seen["body"]["variables"] == {"input": {"threadId": "th_1"}}
    assert not seen["retryable"]


@pytest.mark.asyncio
async def test_execute_mutation_raises_on_payload_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": {
                    "markThreadAsDone": {
                        "thread": None,
                        "error": {
                            "message": "Not allowed",
                            "code": "forbidden",
                            "fields": [{"field": "threadId", "message": "bad"}],
                            "permissionDenials": [{"permission": "thread:setStatus"}],
                        },
                    }
                }
            },
        )

    client = _client(handler)
    with pytest.raises(PlainMutationError) as raised:
        await client.execute_mutation("m", {}, "M", "markThreadAsDone")
    assert raised.value.code == "forbidden"
    assert raised.value.permission_denials == ["thread:setStatus"]
    assert "threadId: bad" in str(raised.value)
    assert '"thread:setStatus"' in str(raised.value)


@pytest.mark.asyncio
async def test_execute_mutation_requires_result_key() -> None:
    client = _client(lambda request: httpx.Response(200, json={"data": {"other": {}}}))
    with pytest.raises(PlainGraphQLError):
        await client.execute_mutation("m", {}, "M", "markThreadAsDone")


@pytest.mark.asyncio
async def test_get_thread_field_schemas_paginates() -> None:
    pages = iter(
        [
            {
                "pageInfo": {"hasNextPage": True, "endCursor": "c1"},
                "edges": [{"node": {"key": "a", "type": "STRING", "enumValues": []}}],
            },
            {
                "pageInfo": {"hasNextPage": False, "endCursor": None},
                "edges": [{"node": {"key": "b", "type": "BOOL", "enumValues": []}}],
            },
        ]
    )
    client = _client(
        lambda request: httpx.Response(
            200, json={"data": {"threadFieldSchemas": next(pages)}}
        )
    )
    schemas = await client.get_thread_field_schemas()
    assert set(schemas) == {"a", "b"}
    assert schemas["b"]["type"] == "BOOL"


@pytest.mark.asyncio
async def test_get_thread_customer_id() -> None:
    client = _client(
        lambda request: httpx.Response(
            200, json={"data": {"thread": {"id": "th_1", "customer": {"id": "c_1"}}}}
        )
    )
    assert await client.get_thread_customer_id("th_1") == "c_1"

    missing = _client(
        lambda request: httpx.Response(200, json={"data": {"thread": None}})
    )
    with pytest.raises(PlainGraphQLError, match="not found"):
        await missing.get_thread_customer_id("th_x")
