import json
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from notion.clients.http.notion_client import NotionClient
from notion.helpers.constants import NOTION_VERSION
from notion.helpers.exceptions import MissingCapabilityError

BASE = "https://api.notion.test/v1"


def _response(status: int, body: Any = None) -> httpx.Response:
    return httpx.Response(
        status,
        json=body if body is not None else {},
        request=httpx.Request("GET", BASE),
    )


@pytest.fixture
def client() -> NotionClient:
    return NotionClient(BASE, "ntn_secret")


async def test_sends_auth_and_version_headers(client: NotionClient) -> None:
    request = AsyncMock(return_value=_response(200, {"id": "u1"}))
    with patch.object(client._http_client, "request", request):
        assert await client.send_api_request("users/u1") == {"id": "u1"}

    method, url = request.call_args.args
    headers = request.call_args.kwargs["headers"]
    assert (method, url) == ("GET", f"{BASE}/users/u1")
    assert headers["Authorization"] == "Bearer ntn_secret"
    assert headers["Notion-Version"] == NOTION_VERSION == "2025-09-03"


async def test_404_returns_empty(client: NotionClient) -> None:
    with patch.object(
        client._http_client, "request", AsyncMock(return_value=_response(404))
    ):
        assert await client.send_api_request("pages/gone") == {}


async def test_403_names_the_missing_capability(client: NotionClient) -> None:
    with patch.object(
        client._http_client, "request", AsyncMock(return_value=_response(403))
    ):
        with pytest.raises(MissingCapabilityError, match="'Read comments'"):
            await client.send_api_request("comments", capability="Read comments")


@pytest.mark.parametrize("status", [401, 500])
async def test_other_errors_raise(client: NotionClient, status: int) -> None:
    with patch.object(
        client._http_client, "request", AsyncMock(return_value=_response(status))
    ):
        with pytest.raises(httpx.HTTPStatusError):
            await client.send_api_request("users")


async def test_get_pagination_follows_cursor_in_query(client: NotionClient) -> None:
    pages = [
        _response(200, {"results": [{"id": 1}], "has_more": True, "next_cursor": "c2"}),
        _response(
            200, {"results": [{"id": 2}], "has_more": False, "next_cursor": None}
        ),
    ]
    request = AsyncMock(side_effect=pages)
    with patch.object(client._http_client, "request", request):
        batches = [b async for b in client.send_paginated_request("users")]

    assert batches == [[{"id": 1}], [{"id": 2}]]
    first, second = (call.kwargs["params"] for call in request.call_args_list)
    assert first == {"page_size": 100}
    assert second == {"page_size": 100, "start_cursor": "c2"}


async def test_post_pagination_sends_cursor_in_body(client: NotionClient) -> None:
    pages = [
        _response(200, {"results": [{"id": 1}], "has_more": True, "next_cursor": "c2"}),
        _response(200, {"results": [], "has_more": False, "next_cursor": None}),
    ]
    request = AsyncMock(side_effect=pages)
    search = {"filter": {"property": "object", "value": "page"}}
    with patch.object(client._http_client, "request", request):
        batches = [
            b
            async for b in client.send_paginated_request(
                "search", method="POST", json=search
            )
        ]

    assert batches == [[{"id": 1}]]  # an empty last page yields nothing
    bodies = [call.kwargs["json"] for call in request.call_args_list]
    assert bodies == [
        {**search, "page_size": 100},
        {**search, "page_size": 100, "start_cursor": "c2"},
    ]
    assert all(call.args[0] == "POST" for call in request.call_args_list)


async def test_pagination_stops_without_next_cursor(client: NotionClient) -> None:
    page = _response(
        200, {"results": [{"id": 1}], "has_more": True, "next_cursor": None}
    )
    request = AsyncMock(return_value=page)
    with patch.object(client._http_client, "request", request):
        batches = [b async for b in client.send_paginated_request("users")]
    assert batches == [[{"id": 1}]]
    assert request.call_count == 1


def test_token_is_not_in_repr(client: NotionClient) -> None:
    assert "ntn_secret" not in json.dumps(client.base_url) + repr(client)
