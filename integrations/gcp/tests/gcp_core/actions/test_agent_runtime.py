import json
from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import port_ocean.context.ocean as ocean_module
import pytest
from port_ocean.context.ocean import PortOceanContext, initialize_port_ocean_context

from gcp_core.actions.agent_runtime import _base_url, read_engine, send_message
from gcp_core.actions.exceptions import (
    MAX_DETAIL_CHARS,
    AgentRuntimeError,
    error_message,
)

ENGINE = "projects/308151239094/locations/us-east1/reasoningEngines/4908008800159531008"


@pytest.fixture(autouse=True)
def mock_ocean_context() -> Generator[None, None, None]:
    mock_app = MagicMock()
    mock_app.config.integration.config = {"search_all_resources_per_minute_quota": 100}
    mock_app.cache_provider = AsyncMock()
    mock_app.cache_provider.get.return_value = None
    initialize_port_ocean_context(mock_app)
    yield
    ocean_module._port_ocean = PortOceanContext(None)


def ok(body: Any = None, content: bytes | None = None) -> MagicMock:
    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.content = content if content is not None else b"{}"
    response.json = MagicMock(return_value=body)
    return response


@pytest.mark.parametrize(
    "name",
    [
        pytest.param(
            "projects/p/locations/evil.example.com?/reasoningEngines/e",
            id="query ends the host",
        ),
        pytest.param(
            "projects/p/locations/u@evil.example.com/reasoningEngines/e",
            id="userinfo replaces it",
        ),
        pytest.param("projects/p/reasoningEngines/e", id="too few segments"),
    ],
)
def test_a_location_cannot_redirect_the_request_host(name: str) -> None:
    """The location is interpolated into the host, so a name that ends it early would send the
    bearer token somewhere else. Asserted against the url builder rather than a request, so a
    failing guard cannot reach the network from a test."""
    with pytest.raises(ValueError):
        _base_url(name)


async def test_the_engine_read_is_bounded_like_the_integration_s_other_reads() -> None:
    from gcp_core.search.paginated_query import DEFAULT_REQUEST_TIMEOUT

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(return_value=ok({"spec": {}})),
    ) as get:
        await read_engine(ENGINE, "tok")

    assert get.await_args is not None
    assert get.await_args.kwargs["timeout"] == DEFAULT_REQUEST_TIMEOUT
    assert get.await_args.kwargs["headers"] == {"Authorization": "Bearer tok"}


async def test_a_send_carries_its_own_timeout_and_is_never_marked_retryable() -> None:
    """A retried POST invokes the agent a second time, so the send must not opt into the shared
    transport's retry policy."""
    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.post",
        AsyncMock(return_value=ok({"task": {"id": "t"}})),
    ) as post:
        body = await send_message(ENGINE, ":streamQuery", {"a": 1}, "tok", 600.0)

    assert body == {"task": {"id": "t"}}
    assert post.await_args is not None
    assert post.await_args.kwargs["timeout"] == 600.0
    assert "extensions" not in post.await_args.kwargs


async def test_an_empty_body_is_not_a_failed_send() -> None:
    """A streaming endpoint can answer with nothing at all once the turn is over."""
    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.post",
        AsyncMock(return_value=ok(content=b"")),
    ):
        assert await send_message(ENGINE, ":streamQuery", {}, "tok", 600.0) is None


async def test_a_body_that_is_not_json_is_not_a_failed_send() -> None:
    """GoogleApiHttpBody is an arbitrary body, so it is under no obligation to parse."""
    response = ok(content=b"not json")
    response.json = MagicMock(side_effect=json.JSONDecodeError("nope", "doc", 0))
    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.post",
        AsyncMock(return_value=response),
    ):
        assert await send_message(ENGINE, ":streamQuery", {}, "tok", 600.0) is None


@pytest.mark.parametrize(
    "body,expected",
    [
        pytest.param({"error": {"message": "nope"}}, "nope", id="object"),
        pytest.param(
            [{"error": {"message": "listed"}}], "listed", id="single-element list"
        ),
        pytest.param({"code": 404, "message": "flat"}, "flat", id="flat inside a 2xx"),
        pytest.param({"error": {}}, "an unspecified error", id="error with no message"),
        pytest.param({"task": {"id": "t"}}, None, id="a success body is not an error"),
        pytest.param("plain text", None, id="not an object"),
    ],
)
async def test_the_error_message_is_read_in_every_shape_this_api_uses(
    body: Any, expected: str | None
) -> None:
    assert error_message(body) == expected


async def test_an_error_body_is_truncated_before_it_reaches_port() -> None:
    response = httpx.Response(
        502, text="x" * 5000, request=httpx.Request("GET", "https://x")
    )

    error = AgentRuntimeError.from_response(response, "Could not read it")

    assert len(str(error)) < MAX_DETAIL_CHARS + 100


async def test_a_task_id_cannot_walk_the_request_path() -> None:
    """The id reaches the request path, so it is checked where the resource name is. The client is
    patched so a failing guard cannot reach the network from a test."""
    from gcp_core.actions.agent_runtime import read_task

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get", AsyncMock()
    ) as get:
        with pytest.raises(ValueError):
            await read_task(ENGINE, "../../tasks/other", "tok", None)

    get.assert_not_awaited()


async def test_the_history_length_reaches_the_request_only_when_asked_for() -> None:
    """Unset returns the whole conversation, which the parameter's own description says, so the
    unset case must send no parameter rather than a zero."""
    from gcp_core.actions.agent_runtime import read_task

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(return_value=ok({"id": "t"})),
    ) as get:
        await read_task(ENGINE, "task-1", "tok", 5)
        assert get.await_args is not None
        assert get.await_args.kwargs["params"] == {"historyLength": 5}

        await read_task(ENGINE, "task-1", "tok", None)
        assert get.await_args.kwargs["params"] is None
