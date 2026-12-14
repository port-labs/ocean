from unittest.mock import AsyncMock, patch

import httpx
import pytest

from litellm.clients.auth.bearer_authenticator import BearerAuthenticator
from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.helpers.exceptions import (
    InvalidTokenError,
    LitellmConfigError,
    LitellmRequestError,
    LitellmResponseError,
    MissingScopeError,
)


def _response(status: int, payload: object | None = None) -> httpx.Response:
    request = httpx.Request("GET", "http://litellm.test/health/readiness")
    if payload is None:
        return httpx.Response(status, request=request)
    return httpx.Response(status, json=payload, request=request)


@pytest.fixture
def client() -> LiteLLMClient:
    return LiteLLMClient("http://litellm.test", BearerAuthenticator("test-token"))


def test_host_must_be_http() -> None:
    with pytest.raises(LitellmConfigError, match="litellmHostUrl"):
        LiteLLMClient("file:///tmp/litellm", BearerAuthenticator("test-token"))


async def test_send_api_request_returns_json(client: LiteLLMClient) -> None:
    response = _response(200, {"status": "healthy"})
    with patch(
        "litellm.clients.http.litellm_client.http_async_client.request",
        AsyncMock(return_value=response),
    ) as request:
        assert await client.send_api_request("health/readiness") == {
            "status": "healthy"
        }

    await_args = request.await_args
    assert await_args is not None
    assert await_args.kwargs["url"] == "http://litellm.test/health/readiness"
    assert await_args.kwargs["headers"]["Authorization"] == "Bearer test-token"


async def test_check_connection_checks_readiness_and_the_token(
    client: LiteLLMClient,
) -> None:
    with patch(
        "litellm.clients.http.litellm_client.http_async_client.request",
        AsyncMock(
            side_effect=[
                _response(200, {"status": "healthy"}),
                _response(200, {"data": []}),
            ]
        ),
    ) as request:
        await client.check_connection()

    urls = [call.kwargs["url"] for call in request.await_args_list]
    assert urls == [
        "http://litellm.test/health/readiness",
        "http://litellm.test/v1/models",
    ]


async def test_check_connection_fails_on_a_rejected_token(
    client: LiteLLMClient,
) -> None:
    with patch(
        "litellm.clients.http.litellm_client.http_async_client.request",
        AsyncMock(
            side_effect=[
                _response(200, {"status": "healthy"}),
                _response(401, {"error": "invalid token"}),
            ]
        ),
    ):
        with pytest.raises(InvalidTokenError, match="v1/models"):
            await client.check_connection()


async def test_404_is_raised(client: LiteLLMClient) -> None:
    with patch(
        "litellm.clients.http.litellm_client.http_async_client.request",
        AsyncMock(return_value=_response(404, {"error": "missing"})),
    ):
        with pytest.raises(httpx.HTTPStatusError):
            await client.send_api_request("health/readiness")


async def test_403_raises_missing_scope(client: LiteLLMClient) -> None:
    with patch(
        "litellm.clients.http.litellm_client.http_async_client.request",
        AsyncMock(return_value=_response(403, {"error": "forbidden"})),
    ):
        with pytest.raises(MissingScopeError, match="v1/agents"):
            await client.send_api_request("v1/agents")


async def test_401_raises_invalid_token(client: LiteLLMClient) -> None:
    with patch(
        "litellm.clients.http.litellm_client.http_async_client.request",
        AsyncMock(return_value=_response(401, {"error": "no token provided"})),
    ):
        with pytest.raises(InvalidTokenError, match="litellmAccessToken"):
            await client.send_api_request("v1/agents")


async def test_server_error_is_raised(client: LiteLLMClient) -> None:
    with patch(
        "litellm.clients.http.litellm_client.http_async_client.request",
        AsyncMock(return_value=_response(500, {"error": "boom"})),
    ):
        with pytest.raises(httpx.HTTPStatusError):
            await client.send_api_request("v1/agents")


async def test_array_response_is_one_page(client: LiteLLMClient) -> None:
    with patch(
        "litellm.clients.http.litellm_client.http_async_client.request",
        AsyncMock(return_value=_response(200, [{"agent_id": "a"}])),
    ):
        batches = [batch async for batch in client.send_paginated_request("v1/agents")]

    assert batches == [[{"agent_id": "a"}]]


async def test_empty_page_stops(client: LiteLLMClient) -> None:
    with patch(
        "litellm.clients.http.litellm_client.http_async_client.request",
        AsyncMock(return_value=_response(200, [])),
    ):
        batches = [batch async for batch in client.send_paginated_request("v1/agents")]

    assert batches == []


async def test_has_more_without_cursor_fails_the_sync(client: LiteLLMClient) -> None:
    payload = {"data": [{"id": "skill-1"}], "has_more": True, "next_page": None}
    with patch(
        "litellm.clients.http.litellm_client.http_async_client.request",
        AsyncMock(return_value=_response(200, payload)),
    ) as request:
        with pytest.raises(LitellmResponseError, match="page size"):
            _batches = [
                batch async for batch in client.send_paginated_request("v1/skills")
            ]

    assert request.await_count == 1


async def test_has_more_false_stops_even_with_next_page(client: LiteLLMClient) -> None:
    payload = {
        "data": [{"id": "skill-1"}],
        "has_more": False,
        "next_page": "http://litellm.test/v1/skills?page=2",
    }
    with patch(
        "litellm.clients.http.litellm_client.http_async_client.request",
        AsyncMock(return_value=_response(200, payload)),
    ) as request:
        batches = [batch async for batch in client.send_paginated_request("v1/skills")]

    assert batches == [[{"id": "skill-1"}]]
    assert request.await_count == 1


async def test_next_page_on_the_same_host_is_followed(client: LiteLLMClient) -> None:
    first = {
        "data": [{"id": "skill-1"}],
        "has_more": True,
        "next_page": "http://litellm.test/v1/skills?limit=1&page=2",
    }
    second = {"data": [{"id": "skill-2"}], "has_more": False, "next_page": None}
    with patch(
        "litellm.clients.http.litellm_client.http_async_client.request",
        AsyncMock(side_effect=[_response(200, first), _response(200, second)]),
    ) as request:
        batches = [batch async for batch in client.send_paginated_request("v1/skills")]

    assert batches == [[{"id": "skill-1"}], [{"id": "skill-2"}]]
    assert request.await_args_list[1].kwargs["url"] == first["next_page"]


async def test_repeated_next_page_fails_the_sync(client: LiteLLMClient) -> None:
    page = {
        "data": [{"id": "skill-1"}],
        "has_more": True,
        "next_page": "http://litellm.test/v1/skills?page=2",
    }
    with patch(
        "litellm.clients.http.litellm_client.http_async_client.request",
        AsyncMock(side_effect=[_response(200, page), _response(200, page)]),
    ) as request:
        with pytest.raises(LitellmResponseError, match="next_page"):
            _batches = [
                batch async for batch in client.send_paginated_request("v1/skills")
            ]

    assert request.await_count == 2


async def test_malformed_page_is_rejected(client: LiteLLMClient) -> None:
    payload = {"data": [{"id": "skill-1"}], "has_more": True, "next_page": {"page": 2}}
    with patch(
        "litellm.clients.http.litellm_client.http_async_client.request",
        AsyncMock(return_value=_response(200, payload)),
    ):
        with pytest.raises(LitellmResponseError, match="v1/skills"):
            _batches = [
                batch async for batch in client.send_paginated_request("v1/skills")
            ]


async def test_unknown_list_shape_is_rejected(client: LiteLLMClient) -> None:
    with patch(
        "litellm.clients.http.litellm_client.http_async_client.request",
        AsyncMock(return_value=_response(200, {"items": [{"id": "x"}]})),
    ):
        with pytest.raises(LitellmResponseError, match="v1/skills"):
            _batches = [
                batch async for batch in client.send_paginated_request("v1/skills")
            ]


async def test_off_host_cursor_is_refused(client: LiteLLMClient) -> None:
    payload = {
        "data": [{"id": "skill-1"}],
        "has_more": True,
        "next_page": "https://evil.example/steal",
    }
    with patch(
        "litellm.clients.http.litellm_client.http_async_client.request",
        AsyncMock(return_value=_response(200, payload)),
    ) as request:
        with pytest.raises(LitellmRequestError, match="litellmHostUrl"):
            _batches = [
                batch async for batch in client.send_paginated_request("v1/skills")
            ]

    assert request.await_count == 1


async def test_non_json_body_raises_a_litellm_error(client: LiteLLMClient) -> None:
    response = httpx.Response(
        200,
        content=b"<html>login</html>",
        headers={"content-type": "text/html"},
        request=httpx.Request("GET", "http://litellm.test/health/readiness"),
    )
    with patch(
        "litellm.clients.http.litellm_client.http_async_client.request",
        AsyncMock(return_value=response),
    ):
        with pytest.raises(LitellmResponseError, match="text/html"):
            await client.send_api_request("health/readiness")
