import json
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from notion.clients.http.notion_client import NotionClient
from notion.clients.models import SearchFilter, SearchRequest
from notion.helpers.constants import NOTION_VERSION
from loguru import logger

from notion.helpers.exceptions import (
    IncompleteResultError,
    ListingNotFoundError,
    MissingCapabilityError,
)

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
    search = SearchRequest(filter=SearchFilter(value="page"))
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
        {**search.model_dump(exclude_none=True), "page_size": 100},
        {
            **search.model_dump(exclude_none=True),
            "page_size": 100,
            "start_cursor": "c2",
        },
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


async def test_error_log_has_no_response_body(client: NotionClient) -> None:
    body = {"message": "untrusted body that must not reach the logs"}
    messages: list[str] = []
    sink = logger.add(lambda message: messages.append(str(message)), level="ERROR")
    try:
        with patch.object(
            client._http_client, "request", AsyncMock(return_value=_response(500, body))
        ):
            with pytest.raises(httpx.HTTPStatusError):
                await client.send_api_request("users")
    finally:
        logger.remove(sink)
    assert messages and not any("untrusted body" in m for m in messages)
    assert "GET users failed with 500" in messages[0]


async def test_incomplete_listing_raises_instead_of_ending(
    client: NotionClient,
) -> None:
    capped = _response(
        200,
        {
            "results": [{"id": 1}],
            "has_more": False,
            "next_cursor": None,
            "request_status": {
                "type": "incomplete",
                "incomplete_reason": "query_result_limit_reached",
            },
        },
    )
    with patch.object(client._http_client, "request", AsyncMock(return_value=capped)):
        with pytest.raises(IncompleteResultError, match="query_result_limit_reached"):
            async for _ in client.send_paginated_request(
                "data_sources/ds/query", method="POST"
            ):
                pass


async def test_complete_request_status_is_a_normal_last_page(
    client: NotionClient,
) -> None:
    done = _response(
        200,
        {
            "results": [{"id": 1}],
            "has_more": False,
            "request_status": {"type": "complete"},
        },
    )
    with patch.object(client._http_client, "request", AsyncMock(return_value=done)):
        batches = [
            b async for b in client.send_paginated_request("search", method="POST")
        ]
    assert batches == [[{"id": 1}]]


async def test_oauth_installation_reads_the_refreshed_token_per_request(
    tmp_path: Any,
) -> None:
    """Port rewrites the token file on refresh without restarting the pod."""
    from port_ocean.context.ocean import ocean

    token_file = tmp_path / "token"
    token_file.write_text("oauth-token-1")

    def load() -> str:
        return token_file.read_text()

    request = AsyncMock(return_value=_response(200, {"id": "u1"}))
    with (
        patch.object(ocean.app.config, "oauth_access_token_file_path", str(token_file)),
        patch.object(ocean.app, "load_external_oauth_access_token", side_effect=load),
    ):
        client = NotionClient(BASE, "ntn_configured")
        with patch.object(client._http_client, "request", request):
            await client.send_api_request("users/u1")
            token_file.write_text("oauth-token-2")
            await client.send_api_request("users/u1")
            retried = client.refresh_request_auth_creds(
                httpx.Request("GET", BASE, headers={"Authorization": "Bearer old"})
            )
    sent = [c.kwargs["headers"]["Authorization"] for c in request.call_args_list]
    assert sent == ["Bearer oauth-token-1", "Bearer oauth-token-2"]
    assert retried.headers["Authorization"] == "Bearer oauth-token-2"


async def test_oauth_installation_falls_back_to_the_configured_token() -> None:
    from port_ocean.context.ocean import ocean

    request = AsyncMock(return_value=_response(200, {}))
    with (
        patch.object(ocean.app.config, "oauth_access_token_file_path", "/missing"),
        patch.object(ocean.app, "load_external_oauth_access_token", return_value=None),
    ):
        client = NotionClient(BASE, "ntn_configured")
        with patch.object(client._http_client, "request", request):
            await client.send_api_request("users/u1")
    assert (
        request.call_args.kwargs["headers"]["Authorization"] == "Bearer ntn_configured"
    )


async def test_a_listing_that_404s_fails_instead_of_reading_as_empty(
    client: NotionClient,
) -> None:
    # An empty listing would make Ocean delete everything the kind held.
    with patch.object(
        client._http_client, "request", AsyncMock(return_value=_response(404))
    ):
        with pytest.raises(ListingNotFoundError):
            async for _ in client.send_paginated_request(
                "data_sources/gone/query", method="POST"
            ):
                pass
        batches = [
            b
            async for b in client.send_paginated_request(
                "comments", params={"block_id": "gone"}, missing_ok=True
            )
        ]
    assert batches == []
