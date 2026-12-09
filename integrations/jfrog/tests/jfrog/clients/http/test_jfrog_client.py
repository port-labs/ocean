from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest

from jfrog.clients.http.jfrog_client import JFrogClient
from jfrog.helpers.constants import AQL_MAX_LENGTH
from jfrog.helpers.exceptions import (
    JFrogApiError,
    JFrogAuthenticationError,
    JFrogPermissionError,
)
from jfrog.helpers.utils import IgnoredError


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


async def test_403_names_the_endpoint_permission_and_docs() -> None:
    client, http = _client(_response(403, {"errors": []}))
    with pytest.raises(JFrogPermissionError) as raised:
        await client.send_api_request("artifactory/api/storageinfo")
    message = str(raised.value)
    assert "'artifactory/api/storageinfo'" in message
    assert "Grant the access token admin" in message
    assert "jfrog.com/help" in message


async def test_ignored_errors_return_none() -> None:
    client, http = _client(_response(404, {"errors": []}))
    assert (
        await client.send_api_request("x", ignored_errors=[IgnoredError(404, "gone")])
        is None
    )


async def test_send_paginated_request_follows_the_offset() -> None:
    client, http = _client(
        _response(200, {"data": [{"n": 1}], "offset": 1}),
        _response(200, {"data": [{"n": 2}], "offset": -1}),
    )
    pages = [
        page
        async for page in client.send_paginated_request(
            "xray/api/v1/artifacts", params={"repo": "r"}, page_size=1
        )
    ]
    assert pages == [[{"n": 1}], [{"n": 2}]]
    assert [c.kwargs["params"] for c in http.request.call_args_list] == [
        {"repo": "r", "num_of_rows": 1, "offset": 0},
        {"repo": "r", "num_of_rows": 1, "offset": 1},
    ]


async def test_send_paginated_request_stops_on_an_offset_that_does_not_advance() -> (
    None
):
    client, http = _client(_response(200, {"data": [{"n": 1}], "offset": 0}))
    pages = [page async for page in client.send_paginated_request("x")]
    assert pages == [[{"n": 1}]]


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
