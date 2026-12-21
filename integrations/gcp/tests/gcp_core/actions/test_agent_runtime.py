import asyncio
import json
from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import port_ocean.context.ocean as ocean_module
import pytest
from port_ocean.context.ocean import PortOceanContext, initialize_port_ocean_context

from gcp_core.actions.agent_runtime import (
    A2A_MESSAGE_SEND_ENDPOINT,
    QUERY_ENDPOINT,
    STREAM_QUERY_ENDPOINT,
    _base_url,
    _quota,
    delete_session,
    read_engine,
    read_session_events,
    send_message,
)
from gcp_core.search.paginated_query import DEFAULT_REQUEST_TIMEOUT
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
    sent = post.await_args.kwargs["timeout"]
    assert sent.read == 600.0
    # Connect keeps the bound every other call here uses, so the whole-turn bound can only fire
    # after a connection was made.
    assert sent.connect == DEFAULT_REQUEST_TIMEOUT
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
            await read_task(ENGINE, "../../tasks/other", "tok")

    get.assert_not_awaited()


async def test_a_session_id_cannot_walk_the_request_path() -> None:
    """The id reaches the request as a query parameter, so it is checked where the task id is. The
    client is patched so a failing guard cannot reach the network from a test."""
    from gcp_core.actions.agent_runtime import create_session

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.post", AsyncMock()
    ) as post:
        with pytest.raises(ValueError):
            await create_session(ENGINE, "../sessions/other", {"userId": "u"}, "tok")

    post.assert_not_awaited()


async def test_the_whole_session_travels_in_the_call_that_creates_it() -> None:
    """Everything a session carries goes in one body. The engine's own create takes only the user,
    the id and the state, so the rest would need a second call after the session existed, and a
    refusal there would leave it behind."""
    from gcp_core.actions.agent_runtime import create_session

    body = {
        "userId": "someone",
        "displayName": "Review",
        "labels": {"team": "platform"},
        "ttl": "86400s",
        "sessionState": {"ticket": "PORT-1"},
    }
    done = ok({"name": "op/1", "done": True, "response": {"name": "x/sessions/chosen"}})
    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.post",
        AsyncMock(return_value=done),
    ) as post:
        session = await create_session(ENGINE, "chosen", body, "tok")

    assert session == {"name": "x/sessions/chosen"}
    assert post.await_args is not None
    assert post.await_args.kwargs["json"] == body
    assert post.await_args.kwargs["params"] == {"sessionId": "chosen"}


async def test_an_unnamed_session_sends_no_session_id() -> None:
    """The engine names it when it is not given one, so an unset input must not reach the request
    as a null."""
    from gcp_core.actions.agent_runtime import create_session

    done = ok({"name": "op/1", "done": True, "response": {"name": "x/sessions/auto"}})
    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.post",
        AsyncMock(return_value=done),
    ) as post:
        await create_session(ENGINE, None, {"userId": "someone"}, "tok")

    assert post.await_args is not None
    assert post.await_args.kwargs["params"] is None


async def test_a_create_waits_for_the_operation_before_answering() -> None:
    """The create answers with an operation, not the session, so returning before it finished
    would hand the next step an id for something that does not exist yet."""
    from gcp_core.actions.agent_runtime import create_session

    pending = ok({"name": "op/1", "done": False})
    finished = ok(
        {"name": "op/1", "done": True, "response": {"name": "x/sessions/late"}}
    )
    with (
        patch(
            "gcp_core.actions.agent_runtime.http_async_client.post",
            AsyncMock(return_value=pending),
        ),
        patch(
            "gcp_core.actions.agent_runtime.http_async_client.get",
            AsyncMock(return_value=finished),
        ) as get,
        patch("gcp_core.actions.agent_runtime.OPERATION_POLL_SECONDS", 0.001),
    ):
        session = await create_session(ENGINE, "late", {"userId": "u"}, "tok")

    assert session == {"name": "x/sessions/late"}
    assert get.await_count == 1


async def test_an_operation_that_failed_is_not_read_as_a_session() -> None:
    """A long-running operation reports its failure in its own body rather than as a status code."""
    from gcp_core.actions.agent_runtime import create_session

    failed = ok(
        {
            "name": "op/1",
            "done": True,
            "error": {"message": "`ttl` must be at least 24 hours."},
        }
    )
    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.post",
        AsyncMock(return_value=failed),
    ):
        with pytest.raises(AgentRuntimeError) as error:
            await create_session(ENGINE, "s", {"userId": "u", "ttl": "60s"}, "tok")

    assert "at least 24 hours" in str(error.value)


async def test_a_json_error_message_is_capped_like_a_plain_one() -> None:
    """The cap is on what reaches Port, and this API answers with JSON, so capping only the
    plain-text fallback would leave the path every real refusal takes unbounded."""
    response = httpx.Response(
        400,
        json={"error": {"message": "x" * 5000}},
        request=httpx.Request("POST", "https://x"),
    )

    error = AgentRuntimeError.from_response(response, "Could not open it")

    assert len(str(error)) < MAX_DETAIL_CHARS + 100


async def test_a_refusal_naming_the_engine_s_own_methods_reaches_port_whole() -> None:
    """Why no action re-reads the engine to check a method before calling it: the refusal already
    lists what the engine publishes, and the list is at the end of the message, so it only helps
    if the whole message survives."""
    message = (
        "Reasoning Engine Execution failed.\nPlease refer to our documentation "
        "(https://docs.cloud.google.com/gemini-enterprise-agent-platform/troubleshooting/"
        "agent-usage) for checking logs and other troubleshooting tips.\nError Details: "
        '{"detail":"Agent Engine Error: User-specified method `not_a_method` not found. '
        "Available methods are: ['async_list_sessions', 'create_session', 'list_sessions', "
        "'register_feedback', 'delete_session', 'async_add_session_to_memory', "
        "'async_get_session', 'async_create_session', 'async_search_memory', "
        "'async_delete_session', 'get_session'].\"}"
    )
    response = httpx.Response(
        400,
        json={"error": {"message": message}},
        request=httpx.Request("POST", "https://x"),
    )

    error = AgentRuntimeError.from_response(response, "Could not open a session")

    assert "'create_session'" in str(error)
    assert "'get_session'].\"}" in str(error)


def events_page(count: int, token: str | None, first: int = 0) -> MagicMock:
    """A page of the events listing. `nextPageToken` is absent, not null, when the listing is
    over, which is what the field's own description says it means."""
    body: dict[str, Any] = {
        "sessionEvents": [
            {"author": "user", "timestamp": f"2026-12-19T12:{first + i:02d}:00Z"}
            for i in range(count)
        ]
    }
    if token is not None:
        body["nextPageToken"] = token
    return ok(body)


async def test_the_conversation_is_assembled_from_every_page() -> None:
    """A page may come back shorter than it was asked for, which the parameter says outright, so
    a short page is not the end of the listing."""
    from gcp_core.actions.agent_runtime import read_session_events

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(
            side_effect=[
                events_page(2, "page-2", first=0),
                events_page(2, None, first=2),
            ]
        ),
    ) as get:
        events, complete = await read_session_events(
            ENGINE, "s-1", 10, None, None, "tok"
        )

    assert len(events) == 4
    assert get.await_count == 2


async def test_each_page_asks_only_for_the_shortfall() -> None:
    """Asking for the full count again on a later page would overshoot it."""
    from gcp_core.actions.agent_runtime import read_session_events

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(
            side_effect=[events_page(2, "page-2"), events_page(1, None, first=2)]
        ),
    ) as get:
        await read_session_events(ENGINE, "s-1", 5, None, None, "tok")

    asked = [call.kwargs["params"]["pageSize"] for call in get.await_args_list]
    assert asked == [5, 3]
    assert get.await_args_list[0].kwargs["params"].get("pageToken") is None
    assert get.await_args_list[1].kwargs["params"]["pageToken"] == "page-2"


async def test_reaching_the_count_stops_the_reading() -> None:
    """The listing can run much longer than the caller asked to see, and a run holds a worker
    while it reads."""
    from gcp_core.actions.agent_runtime import read_session_events

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(return_value=events_page(2, "there-is-always-more")),
    ) as get:
        events, complete = await read_session_events(
            ENGINE, "s-1", 2, None, None, "tok"
        )

    assert get.await_count == 1
    assert len(events) == 2


async def test_no_more_than_the_count_is_returned() -> None:
    """The service decides its own page sizes, so a page can carry more than the shortfall."""
    from gcp_core.actions.agent_runtime import read_session_events

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(return_value=events_page(10, None)),
    ):
        events, complete = await read_session_events(
            ENGINE, "s-1", 3, None, None, "tok"
        )

    assert len(events) == 3


async def test_a_listing_with_no_events_at_all_ends() -> None:
    from gcp_core.actions.agent_runtime import read_session_events

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(return_value=ok({})),
    ) as get:
        assert await read_session_events(ENGINE, "s-1", 10, None, None, "tok") == (
            [],
            True,
        )

    assert get.await_count == 1


async def test_ordering_and_filtering_reach_the_request_only_when_asked_for() -> None:
    """Unset must send no parameter: the endpoint refuses anything but a timestamp on either, so
    an invented default would be refused on every call."""
    from gcp_core.actions.agent_runtime import read_session_events

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(return_value=events_page(1, None)),
    ) as get:
        await read_session_events(ENGINE, "s-1", 1, None, None, "tok")
        assert get.await_args is not None
        assert set(get.await_args.kwargs["params"]) == {"pageSize"}

        await read_session_events(
            ENGINE,
            "s-1",
            1,
            "timestamp desc",
            'timestamp>="2026-01-01T00:00:00Z"',
            "tok",
        )
        assert get.await_args is not None
        params = get.await_args.kwargs["params"]
        assert params["orderBy"] == "timestamp desc"
        assert params["filter"] == 'timestamp>="2026-01-01T00:00:00Z"'


async def test_a_session_id_cannot_walk_the_events_path() -> None:
    from gcp_core.actions.agent_runtime import read_session_events

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get", AsyncMock()
    ) as get:
        with pytest.raises(ValueError):
            await read_session_events(
                ENGINE, "../../sessions/other", 10, None, None, "tok"
            )

    get.assert_not_awaited()


async def test_a_listing_that_offers_a_page_but_adds_nothing_is_stopped() -> None:
    """Reaching the count is the only other thing that ends the reading, so a page carrying a
    token and no events would never be left: the run would hold one of the pod's action workers
    until the process died. Three pages are offered and only one may be taken."""
    from gcp_core.actions.agent_runtime import read_session_events

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(
            side_effect=[
                ok({"sessionEvents": [], "nextPageToken": "more"}),
                ok({"sessionEvents": [], "nextPageToken": "more"}),
                ok({"sessionEvents": [], "nextPageToken": "more"}),
            ]
        ),
    ) as get:
        events, complete = await read_session_events(
            ENGINE, "s-1", 10, None, None, "tok"
        )

    assert (events, complete) == ([], False)
    assert get.await_count == 1


async def test_a_short_page_mid_listing_is_still_followed() -> None:
    """A page may come back shorter than asked for without the listing being over, so only a page
    adding nothing at all ends it early."""
    from gcp_core.actions.agent_runtime import read_session_events

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(
            side_effect=[
                events_page(1, "page-2", first=0),
                events_page(1, "page-3", first=1),
                events_page(1, None, first=2),
            ]
        ),
    ) as get:
        events, complete = await read_session_events(
            ENGINE, "s-1", 10, None, None, "tok"
        )

    assert len(events) == 3
    assert get.await_count == 3


async def test_a_turn_that_never_finishes_is_cut_off_at_the_bound() -> None:
    """httpx bounds each read, not the turn, so an agent that keeps emitting would outlast any
    value passed to it. The whole-turn bound is what stops it."""
    from gcp_core.actions.agent_runtime import send_message

    async def never_finishes(*args: Any, **kwargs: Any) -> Any:
        await asyncio.sleep(30)

    with patch("gcp_core.actions.agent_runtime.http_async_client.post", never_finishes):
        with pytest.raises(TimeoutError):
            await send_message(ENGINE, ":streamQuery", {}, "tok", 0.05)


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.ConnectTimeout("no connection"), id="connect"),
        pytest.param(httpx.PoolTimeout("no slot"), id="pool"),
        pytest.param(httpx.ReadTimeout("no answer"), id="read"),
    ],
)
async def test_a_poll_that_fails_does_not_mean_the_create_was_refused(
    failure: Exception,
) -> None:
    """The create was accepted before the first poll, so a connection failing while the operation
    is watched cannot mean nothing was created."""
    from gcp_core.actions.agent_runtime import create_session
    from gcp_core.actions.exceptions import AgentRuntimeError

    pending = ok({"name": "op/1", "done": False})
    with (
        patch(
            "gcp_core.actions.agent_runtime.http_async_client.post",
            AsyncMock(return_value=pending),
        ),
        patch(
            "gcp_core.actions.agent_runtime.http_async_client.get",
            AsyncMock(side_effect=failure),
        ),
        patch("gcp_core.actions.agent_runtime.OPERATION_POLL_SECONDS", 0.001),
    ):
        with pytest.raises(AgentRuntimeError) as error:
            await create_session(ENGINE, "s", {"userId": "u"}, "tok")

    assert "accepted the request but whether it finished is unknown" in str(error.value)


async def test_a_session_is_read_at_its_own_address() -> None:
    """The read addresses the session directly, so the id it was asked for is the one in the URL."""
    from gcp_core.actions.agent_runtime import read_session

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(return_value=ok({"userId": "jason"})),
    ) as get:
        session = await read_session(ENGINE, "s-1", "tok")

    assert session == {"userId": "jason"}
    assert get.await_args is not None
    assert get.await_args.args[0].endswith(f"{ENGINE}/sessions/s-1")


async def test_a_close_waits_for_the_operation_it_started() -> None:
    """`sessions.delete` answers with an operation, as the create does, so a close that returned
    before it finished would report a session gone while it was still going."""
    from gcp_core.actions.agent_runtime import delete_session

    with (
        patch(
            "gcp_core.actions.agent_runtime.http_async_client.delete",
            AsyncMock(return_value=ok({"name": "operations/op-1", "done": False})),
        ),
        patch(
            "gcp_core.actions.agent_runtime.http_async_client.get",
            AsyncMock(
                return_value=ok(
                    {"name": "operations/op-1", "done": True, "response": {}}
                )
            ),
        ) as poll,
        patch("gcp_core.actions.agent_runtime.OPERATION_POLL_SECONDS", 0.001),
    ):
        await delete_session(ENGINE, "s-1", "tok")

    assert poll.await_count == 1
    assert poll.await_args is not None
    assert "operations/op-1" in poll.await_args.args[0]


async def test_a_task_read_addresses_the_a2a_passthrough() -> None:
    """The typed a2aTasks collection and the A2A passthrough are two surfaces. A task opened by a
    send lives on the passthrough, which is the one addressed here."""
    from gcp_core.actions.agent_runtime import read_task

    task = {
        "id": "task-1",
        "contextId": "ctx-1",
        "status": {"state": "completed", "message": {"content": [{"text": "done"}]}},
    }

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(return_value=ok(task)),
    ) as get:
        assert await read_task(ENGINE, "task-1", "tok") == task

    assert get.await_args is not None
    url, kwargs = get.await_args.args[0], get.await_args.kwargs
    assert url == f"{_base_url(ENGINE)}/a2a/v1/tasks/task-1"
    assert kwargs["headers"] == {"Authorization": "Bearer tok"}
    assert kwargs["timeout"] == DEFAULT_REQUEST_TIMEOUT


async def test_a_task_read_on_an_engine_without_a2a_is_raised_not_swallowed() -> None:
    """Measured against a deployed engine that serves :query and :streamQuery: the passthrough
    answers 400, not 404, and its message names what to do. The executor turns the status into that
    message, so the read must not absorb it."""
    from gcp_core.actions.agent_runtime import read_task

    refusal = MagicMock()
    refusal.status_code = 400
    refusal.raise_for_status = MagicMock(
        side_effect=httpx.HTTPStatusError("400", request=MagicMock(), response=refusal)
    )

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(return_value=refusal),
    ):
        with pytest.raises(httpx.HTTPStatusError):
            await read_task(ENGINE, "task-1", "tok")


async def test_a_create_answered_without_an_operation_is_not_reported_as_opened() -> (
    None
):
    """The create answers with a long-running operation, and the session only exists once it
    finishes. With no operation to wait on there is nothing to poll, so this fails rather than
    reporting a session it never confirmed."""
    from gcp_core.actions.agent_runtime import create_session

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.post",
        AsyncMock(return_value=ok({})),
    ):
        with pytest.raises(AgentRuntimeError) as error:
            await create_session(ENGINE, "sess-1", {"userId": "jason"}, "tok")

    assert "no operation to wait on" in str(error.value)


async def test_reaching_the_cap_does_not_report_the_conversation_as_whole() -> None:
    """The cap is how much was asked for, not how much there is, and a token still offered means
    the listing holds more."""
    page = ok(
        {
            "sessionEvents": [{"author": "user"}, {"author": "agent"}],
            "nextPageToken": "more",
        }
    )
    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(return_value=page),
    ):
        events, complete = await read_session_events(
            ENGINE, "s-1", 2, None, None, "tok"
        )

    assert len(events) == 2
    assert complete is False


async def test_a_close_the_operation_refuses_says_so_as_a_close() -> None:
    """The poll is shared with the create, so its reason has to name the call it is serving."""
    refused = ok(
        {
            "name": "operations/op-1",
            "done": True,
            "error": {"code": 7, "message": "Permission denied"},
        }
    )
    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.delete",
        AsyncMock(return_value=refused),
    ):
        with pytest.raises(AgentRuntimeError) as error:
            await delete_session(ENGINE, "s-1", "tok")

    assert "close the session" in str(error.value)
    assert "open the session" not in str(error.value)


def test_a_failure_inside_a_success_is_cut_to_the_same_length_as_a_refusal() -> None:
    """The same upstream string reaches a Port run message either way, so one cap governs both."""
    long_message = "x" * (MAX_DETAIL_CHARS + 500)

    wrapped = error_message({"error": {"message": long_message}})
    flat = error_message({"code": 498, "message": long_message})

    assert wrapped is not None and len(wrapped) == MAX_DETAIL_CHARS
    assert flat is not None and len(flat) == MAX_DETAIL_CHARS


def test_a_global_agent_is_addressed_on_the_host_that_serves_global() -> None:
    """There is no `global-aiplatform` host: it answers with an HTML error page, which would then
    be reported as the reason the run failed. The resync half resolves it the same way.
    """
    regional = "projects/p/locations/us-central1/reasoningEngines/1"
    everywhere = "projects/p/locations/global/reasoningEngines/1"

    assert _base_url(regional).startswith(
        "https://us-central1-aiplatform.googleapis.com/"
    )
    assert _base_url(everywhere).startswith("https://aiplatform.googleapis.com/")


async def test_the_whole_conversation_read_is_bounded_not_just_each_page() -> None:
    """Every page is a request of its own and nothing upstream bounds the executor, so a listing
    that keeps offering pages must not hold a worker indefinitely."""

    async def never_ends(*args: Any, **kwargs: Any) -> httpx.Response:
        await asyncio.sleep(3600)
        raise AssertionError("unreachable")

    with (
        patch("gcp_core.actions.agent_runtime.DEFAULT_REQUEST_TIMEOUT", 0.05),
        patch(
            "gcp_core.actions.agent_runtime.http_async_client.get",
            AsyncMock(side_effect=never_ends),
        ),
    ):
        with pytest.raises(TimeoutError):
            await read_session_events(ENGINE, "s-1", 1000, None, None, "tok")


@pytest.mark.parametrize(
    "endpoint, spends",
    [
        (A2A_MESSAGE_SEND_ENDPOINT, "A2AAgentPostRequestsPerMinutePerProject"),
        (STREAM_QUERY_ENDPOINT, "QueryReasoningEngineRequestsPerMinutePerProject"),
        (QUERY_ENDPOINT, "QueryReasoningEngineRequestsPerMinutePerProject"),
    ],
)
async def test_a_send_waits_on_the_allowance_its_endpoint_actually_spends(
    endpoint: str, spends: str
) -> None:
    """A2A sends and the query endpoints draw on separate per-minute allowances, 60 and 180, so
    holding both to one of them either throttles the faster or over-runs the slower."""
    asked: list[str] = []

    async def record(name: str, quota_id: str) -> AsyncMock:
        asked.append(quota_id)
        return AsyncMock()

    with (
        patch("gcp_core.actions.agent_runtime._quota", side_effect=record),
        patch(
            "gcp_core.actions.agent_runtime.http_async_client.post",
            AsyncMock(
                return_value=httpx.Response(
                    200,
                    json={"output": "ok"},
                    request=httpx.Request("POST", "https://x"),
                )
            ),
        ),
    ):
        await send_message(ENGINE, endpoint, {"input": {}}, "tok", 30)

    assert asked == [spends]


async def test_a_session_is_held_to_the_session_allowance_not_the_engine_s() -> None:
    """Opening and closing a session spends the 500/min session write allowance. The engine write
    allowance is 20/min and covers creating and deleting engines, which no action here does, so
    holding a session to it would throttle it twenty-five times tighter than GCP does.
    """
    asked: list[str] = []

    async def record(name: str, quota_id: str) -> AsyncMock:
        asked.append(quota_id)
        return AsyncMock()

    with (
        patch("gcp_core.actions.agent_runtime._quota", side_effect=record),
        patch(
            "gcp_core.actions.agent_runtime.http_async_client.delete",
            AsyncMock(
                return_value=httpx.Response(
                    200,
                    json={
                        "name": "operations/op-1",
                        "done": True,
                        "response": {},
                    },
                    request=httpx.Request("DELETE", "https://x"),
                )
            ),
        ),
    ):
        await delete_session(ENGINE, "s-1", "tok")

    assert asked == ["SessionWriteRequestsPerMinutePerProject"]


async def test_two_regions_of_one_project_do_not_share_a_window() -> None:
    """Every allowance GCP publishes for these calls is per project and per region, so a burst
    against one region must not delay a region whose own allowance is untouched."""
    other = ENGINE.replace("us-east1", "us-central1")

    first = await _quota(ENGINE, "QueryReasoningEngineRequestsPerMinutePerProject")
    same = await _quota(ENGINE, "QueryReasoningEngineRequestsPerMinutePerProject")
    elsewhere = await _quota(other, "QueryReasoningEngineRequestsPerMinutePerProject")

    assert first is same
    assert first is not elsewhere
