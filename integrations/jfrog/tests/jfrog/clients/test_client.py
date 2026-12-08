from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest

from jfrog.clients.client import AQL_MAX_LENGTH, JFrogClient
from jfrog.clients.client_factory import ClientFactory
from jfrog.helpers.exceptions import (
    JFrogApiError,
    JFrogAuthenticationError,
    JFrogPermissionError,
)


def _response(status: int, body: Any = None) -> httpx.Response:
    request = httpx.Request("GET", "https://acme.jfrog.io/x")
    if body is None:
        return httpx.Response(status, request=request)
    return httpx.Response(status, json=body, request=request)


def _client(*responses: httpx.Response) -> tuple[JFrogClient, AsyncMock]:
    client = JFrogClient("https://acme.jfrog.io/", "token")
    http = AsyncMock()
    http.request = AsyncMock(side_effect=list(responses))
    client._http_client = http
    return client, http


async def test_send_api_request_sends_bearer_token() -> None:
    client, http = _client(_response(200, [{"key": "libs"}]))
    assert await client.send_api_request("artifactory/api/repositories") == [
        {"key": "libs"}
    ]
    kwargs = http.request.call_args.kwargs
    assert kwargs["url"] == "https://acme.jfrog.io/artifactory/api/repositories"
    assert kwargs["headers"]["Authorization"] == "Bearer token"


async def test_empty_response_returns_none() -> None:
    client, http = _client(_response(204))
    assert await client.send_api_request("x", method="DELETE") is None


@pytest.mark.parametrize(
    "status, error",
    [
        (401, JFrogAuthenticationError),
        (403, JFrogPermissionError),
        (404, JFrogApiError),
    ],
)
async def test_http_errors_are_mapped(status: int, error: type[Exception]) -> None:
    client, http = _client(_response(status, {"errors": []}))
    with pytest.raises(error):
        await client.send_api_request("x")


async def test_run_aql_posts_text_plain() -> None:
    client, http = _client(_response(200, {"results": [{"name": "a"}]}))
    assert await client.run_aql('items.find({"repo":"libs"})') == [{"name": "a"}]
    kwargs = http.request.call_args.kwargs
    assert kwargs["method"] == "POST"
    assert kwargs["headers"]["Content-Type"] == "text/plain"
    assert kwargs["content"] == 'items.find({"repo":"libs"})'


async def test_run_aql_rejects_long_queries() -> None:
    client, http = _client()
    with pytest.raises(JFrogApiError):
        await client.run_aql("x" * AQL_MAX_LENGTH)


async def test_paginate_aql_stops_on_short_page() -> None:
    client, http = _client(
        _response(200, {"results": [{"n": 1}, {"n": 2}]}),
        _response(200, {"results": [{"n": 3}]}),
    )
    pages = [page async for page in client.paginate_aql("items.find()", page_size=2)]
    assert pages == [[{"n": 1}, {"n": 2}], [{"n": 3}]]
    queries = [c.kwargs["content"] for c in http.request.call_args_list]
    assert queries == [
        "items.find().offset(0).limit(2)",
        "items.find().offset(2).limit(2)",
    ]


def test_client_factory_reuses_client() -> None:
    client = ClientFactory.get_client()
    assert client is ClientFactory.get_client()
    assert client.base_url == "https://acme.jfrog.io"
