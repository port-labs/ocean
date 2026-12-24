import asyncio
import json
from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import port_ocean.context.ocean as ocean_module
import pytest
from port_ocean.context.ocean import PortOceanContext, initialize_port_ocean_context

from gcp_core.actions.agent_runtime import _wait_for_quota as wait_for_quota
from gcp_core.helpers.ratelimiter.fixed_window import FixedWindowLimiter
from gcp_core.actions.agent_runtime import (
    _base_url,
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
def unlimited() -> Generator[None, None, None]:
    """These tests exercise the transport. The quota wait is counted and tested separately, and
    reaching it here would ask Cloud Quotas for a real answer."""
    with patch(
        "gcp_core.actions.agent_runtime._wait_for_quota", AsyncMock(return_value=None)
    ):
        yield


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
        body = await send_message(
            ENGINE, ":streamQuery", {"a": 1}, "tok", 600.0, "query"
        )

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
        assert (
            await send_message(ENGINE, ":streamQuery", {}, "tok", 600.0, "query")
            is None
        )


async def test_a_body_that_is_not_json_is_answered_as_the_text_it_was() -> None:
    """GoogleApiHttpBody is an arbitrary body, so it is under no obligation to parse. Answering
    None for it would be indistinguishable from the empty body a failed turn arrives as.
    """
    response = ok(content=b"not json")
    response.text = "not json"
    response.json = MagicMock(side_effect=json.JSONDecodeError("nope", "doc", 0))
    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.post",
        AsyncMock(return_value=response),
    ):
        assert (
            await send_message(ENGINE, ":streamQuery", {}, "tok", 600.0, "query")
            == "not json"
        )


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
        events, complete = await read_session_events(ENGINE, "s-1", 10, None, "tok")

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
        await read_session_events(ENGINE, "s-1", 5, None, "tok")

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
        events, complete = await read_session_events(ENGINE, "s-1", 2, None, "tok")

    assert get.await_count == 1
    assert len(events) == 2


async def test_no_more_than_the_count_is_returned() -> None:
    """The service decides its own page sizes, so a page can carry more than the shortfall."""
    from gcp_core.actions.agent_runtime import read_session_events

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(return_value=events_page(10, None)),
    ):
        events, complete = await read_session_events(ENGINE, "s-1", 3, None, "tok")

    assert len(events) == 3


async def test_a_listing_with_no_events_at_all_ends() -> None:
    from gcp_core.actions.agent_runtime import read_session_events

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(return_value=ok({})),
    ) as get:
        assert await read_session_events(ENGINE, "s-1", 10, None, "tok") == (
            [],
            True,
        )

    assert get.await_count == 1


async def test_ordering_reaches_the_request_only_when_asked_for() -> None:
    """Unset must send no parameter: the endpoint orders by timestamp on its own, and refuses any
    other field."""
    from gcp_core.actions.agent_runtime import read_session_events

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(return_value=events_page(1, None)),
    ) as get:
        await read_session_events(ENGINE, "s-1", 1, None, "tok")
        assert get.await_args is not None
        assert set(get.await_args.kwargs["params"]) == {"pageSize"}

        await read_session_events(ENGINE, "s-1", 1, "timestamp desc", "tok")
        assert get.await_args is not None
        assert get.await_args.kwargs["params"]["orderBy"] == "timestamp desc"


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
        events, complete = await read_session_events(ENGINE, "s-1", 10, None, "tok")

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
        events, complete = await read_session_events(ENGINE, "s-1", 10, None, "tok")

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
            await send_message(ENGINE, ":streamQuery", {}, "tok", 0.05, "query")


async def test_a_poll_the_service_refuses_is_reported_as_a_failed_create() -> None:
    from gcp_core.actions.agent_runtime import create_session

    refused = httpx.Response(
        503,
        json={"error": {"message": "backend unavailable"}},
        request=httpx.Request("GET", "https://example.test/operations/1"),
    )
    pending = ok({"name": "op/1", "done": False})
    with (
        patch(
            "gcp_core.actions.agent_runtime.http_async_client.post",
            AsyncMock(return_value=pending),
        ),
        patch(
            "gcp_core.actions.agent_runtime.http_async_client.get",
            AsyncMock(return_value=refused),
        ),
        patch("gcp_core.actions.agent_runtime.OPERATION_POLL_SECONDS", 0.001),
    ):
        with pytest.raises(AgentRuntimeError, match="backend unavailable"):
            await create_session(ENGINE, "s", {"userId": "u"}, "tok")


async def test_a_poll_that_loses_its_connection_propagates() -> None:
    from gcp_core.actions.agent_runtime import create_session

    pending = ok({"name": "op/1", "done": False})
    with (
        patch(
            "gcp_core.actions.agent_runtime.http_async_client.post",
            AsyncMock(return_value=pending),
        ),
        patch(
            "gcp_core.actions.agent_runtime.http_async_client.get",
            AsyncMock(side_effect=httpx.ReadTimeout("no answer")),
        ),
        patch("gcp_core.actions.agent_runtime.OPERATION_POLL_SECONDS", 0.001),
    ):
        with pytest.raises(httpx.ReadTimeout):
            await create_session(ENGINE, "s", {"userId": "u"}, "tok")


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
    answers 400, not 404, and its message names what to do. The read turns the status into this
    action's own error rather than absorbing it, so the reason still reaches Port."""
    from gcp_core.actions.agent_runtime import read_task

    refusal = httpx.Response(
        400,
        json={"error": {"message": "A2A is not enabled on this engine"}},
        request=httpx.Request("GET", "https://x"),
    )

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.get",
        AsyncMock(return_value=refusal),
    ):
        with pytest.raises(AgentRuntimeError) as error:
            await read_task(ENGINE, "task-1", "tok")

    assert "read task task-1" in str(error.value)
    assert "A2A is not enabled on this engine" in str(error.value)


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
        events, complete = await read_session_events(ENGINE, "s-1", 2, None, "tok")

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

    assert "close session s-1" in str(error.value)
    assert "open a session" not in str(error.value)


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
            await read_session_events(ENGINE, "s-1", 1000, None, "tok")


async def test_a_close_is_never_sent_twice_by_the_transport() -> None:
    """A close that succeeded and then lost its response, or answered 502, would otherwise be sent
    again by the shared client, which retries DELETE. The second one answers 404 against a live
    engine, so the retry turns a close that worked into a reported failure."""
    delete = AsyncMock(
        return_value=httpx.Response(
            200,
            json={"name": "operations/op-1", "done": True, "response": {}},
            request=httpx.Request("DELETE", "https://x"),
        )
    )
    with patch("gcp_core.actions.agent_runtime.http_async_client.delete", delete):
        await delete_session(ENGINE, "s-1", "tok")

    assert delete.call_args.kwargs["extensions"] == {"skip_retry": True}


async def test_an_operation_that_finished_carrying_nothing_is_not_an_empty_session() -> (
    None
):
    """A finished operation with no `response` says nothing about the session, so answering with
    an empty one would let the caller report an outcome it does not have."""
    from gcp_core.actions.agent_runtime import create_session

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.post",
        AsyncMock(return_value=ok({"name": "operations/1", "done": True})),
    ):
        session = await create_session(ENGINE, "sess-1", {"userId": "jason"}, "tok")

    assert session is None


async def test_a_send_and_a_cancel_share_one_window_per_project_and_region() -> None:
    """Both are POSTs against the same quota, so a cancel spends a send's slot. Keyed per region
    because the grant is per region: one bucket a project would hold an org to one region's
    share."""
    import gcp_core.actions.agent_runtime as module

    module._LIMITERS.clear()

    east = "projects/p/locations/us-east1/reasoningEngines/1"
    west = "projects/p/locations/us-west1/reasoningEngines/1"
    built = FixedWindowLimiter(max_rate=60, time_period=61)

    async def fake_limiter(quota_id: str, project: str, region: str) -> Any:
        key = (quota_id, project, region)
        return module._LIMITERS.setdefault(
            key, built if region == "us-east1" else FixedWindowLimiter(60, 61)
        )

    with patch.object(module, "_limiter_for", fake_limiter):
        await wait_for_quota(east, module.A2A_POST_QUOTA)
        await wait_for_quota(east, module.A2A_POST_QUOTA)
        await wait_for_quota(west, module.A2A_POST_QUOTA)

    assert built.get_metrics()["current_window_usage"] == 2
    module._LIMITERS.clear()


async def test_the_send_and_the_query_paths_count_against_different_quotas() -> None:
    """A2A posts are granted 60 a minute and `:query` 180, so one bucket would hold the looser
    endpoint to the tighter grant."""
    import gcp_core.actions.agent_runtime as module

    seen: list[str] = []

    async def record(quota_id: str, project: str, region: str) -> Any:
        seen.append(quota_id)
        return FixedWindowLimiter(max_rate=60, time_period=61)

    with patch.object(module, "_limiter_for", record):
        for endpoint in (
            module.A2A_MESSAGE_SEND_ENDPOINT,
            module.STREAM_QUERY_ENDPOINT,
            module.QUERY_ENDPOINT,
        ):
            await wait_for_quota(ENGINE, module._quota_for(endpoint))

    assert seen == [module.A2A_POST_QUOTA, module.QUERY_QUOTA, module.QUERY_QUOTA]


async def test_a_window_that_stays_full_reports_our_own_limit_not_the_agent() -> None:
    """The wait is bounded by one window. Past that the message names the integration's share,
    because reporting it as a transport failure would blame the agent for our queue."""
    import gcp_core.actions.agent_runtime as module

    class FullWindow:
        """A window that never frees up. Driving the real limiter to that state means racing its
        own clock, and the behaviour under test is how the refusal is reported."""

        time_period = 60.0

        async def acquire(self, timeout: float | None = None) -> None:
            raise TimeoutError

    async def exhausted(quota_id: str, project: str, region: str) -> Any:
        return FullWindow()

    with patch.object(module, "_limiter_for", exhausted):
        with pytest.raises(AgentRuntimeError) as error:
            await wait_for_quota(ENGINE, module.A2A_POST_QUOTA)

    message = str(error.value)
    assert "integration's own share" in message
    assert module.A2A_POST_QUOTA in message


async def test_each_region_gets_its_own_window_and_is_reused_after() -> None:
    """The grant is per region, so two regions are two windows. The second call for a region it
    already holds must reuse that one, or the count restarts every run."""
    import gcp_core.actions.agent_runtime as module
    from gcp_core.helpers.ratelimiter import overrides

    module._LIMITERS.clear()
    with patch.object(
        overrides.A2AAgentPostRequestsPerMinutePerRegion,
        "limiter",
        AsyncMock(side_effect=lambda project: FixedWindowLimiter(60, 61)),
    ):
        east = await module._limiter_for(module.A2A_POST_QUOTA, "p", "us-east1")
        west = await module._limiter_for(module.A2A_POST_QUOTA, "p", "us-west1")
        east_again = await module._limiter_for(module.A2A_POST_QUOTA, "p", "us-east1")

    assert east is not west
    assert east_again is east
    module._LIMITERS.clear()


async def test_a_send_counts_against_the_quota_before_it_is_made() -> None:
    """Counted before the request, not after: a 429 on a POST is not resent by the transport."""
    import gcp_core.actions.agent_runtime as module

    waited = AsyncMock(return_value=None)
    with (
        patch.object(module, "_wait_for_quota", waited),
        patch(
            "gcp_core.actions.agent_runtime.http_async_client.post",
            AsyncMock(return_value=ok({"done": True})),
        ),
    ):
        await send_message(ENGINE, ":streamQuery", {}, "tok", 600.0, "query")

    waited.assert_awaited_once_with(ENGINE, module.QUERY_QUOTA)


async def test_a_cancel_counts_against_the_quota_before_it_is_made() -> None:
    """A cancel is a POST against the same quota a send spends."""
    import gcp_core.actions.agent_runtime as module

    waited = AsyncMock(return_value=None)
    with (
        patch.object(module, "_wait_for_quota", waited),
        patch(
            "gcp_core.actions.agent_runtime.http_async_client.post",
            AsyncMock(return_value=ok({"id": "t-1"})),
        ),
    ):
        await module.cancel_task(ENGINE, "t-1", "tok")

    waited.assert_awaited_once_with(ENGINE, module.A2A_POST_QUOTA)


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(["an event"], id="a list"),
        pytest.param("not an object", id="a string"),
        pytest.param(None, id="null"),
        pytest.param(7, id="a number"),
    ],
)
async def test_a_body_that_is_not_an_object_is_translated_not_left_to_escape(
    payload: Any,
) -> None:
    """`.get` on a list, a string or null raises where nothing translates it, so a call that in
    fact succeeded is reported to whoever triggered the action as a failed run."""
    import gcp_core.actions.agent_runtime as module

    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.json = MagicMock(return_value=payload)

    with pytest.raises(AgentRuntimeError) as error:
        module._body(response, "read a thing")

    assert "rather than an object" in str(error.value)


@pytest.mark.parametrize(
    "call",
    [
        pytest.param("read_engine", id="the engine read"),
        pytest.param("read_task", id="the task read"),
        pytest.param("read_session", id="the session read"),
        pytest.param("cancel_task", id="the cancel"),
    ],
)
async def test_every_call_that_reads_an_object_goes_through_the_check(
    call: str,
) -> None:
    """One guard covers them because they share it. A call added later that parses its own body
    would not be covered, which is why none of them parses its own body."""
    import gcp_core.actions.agent_runtime as module

    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.json = MagicMock(return_value=["not an object"])
    verb = "post" if call == "cancel_task" else "get"
    args = {
        "read_engine": (ENGINE, "tok"),
        "read_task": (ENGINE, "t-1", "tok"),
        "read_session": (ENGINE, "s-1", "tok"),
        "cancel_task": (ENGINE, "t-1", "tok"),
    }[call]

    with patch(
        f"gcp_core.actions.agent_runtime.http_async_client.{verb}",
        AsyncMock(return_value=response),
    ):
        with pytest.raises(AgentRuntimeError) as error:
            await getattr(module, call)(*args)

    assert "rather than an object" in str(error.value)


async def test_the_wait_outlasts_the_window_it_is_waiting_on() -> None:
    """`acquire` tests its timeout at the top of each turn, before it tests whether the window
    reset. A wait of exactly one window can therefore expire on the reset it was waiting for, so
    the bound has to clear the window rather than match it."""
    import gcp_core.actions.agent_runtime as module

    seen: list[float] = []

    class Window:
        time_period = 60.0

        async def acquire(self, timeout: float | None = None) -> None:
            assert timeout is not None
            seen.append(timeout)

    async def window(quota_id: str, project: str, region: str) -> Any:
        return Window()

    with patch.object(module, "_limiter_for", window):
        await wait_for_quota(ENGINE, module.A2A_POST_QUOTA)

    assert seen == [60.0 + module.QUOTA_WAIT_MARGIN]
    assert seen[0] > Window.time_period


async def test_a_quota_with_no_limiter_is_refused_not_counted_against_another() -> None:
    """Four A2A quotas are granted separately on this service, so a fifth added here must not
    quietly spend the reasoning engine's grant."""
    import gcp_core.actions.agent_runtime as module

    with pytest.raises(AgentRuntimeError) as error:
        await module._limiter_for(
            "A2AAgentGetRequestsPerMinutePerProjectPerRegion", "p", "r"
        )

    assert "No rate limiter is defined" in str(error.value)


def test_each_endpoint_names_the_quota_its_requests_are_granted_from() -> None:
    """Google grants A2A posts and reasoning engine queries from separate buckets."""
    import gcp_core.actions.agent_runtime as module

    assert module._quota_for(module.A2A_MESSAGE_SEND_ENDPOINT) == module.A2A_POST_QUOTA
    assert module._quota_for(module.STREAM_QUERY_ENDPOINT) == module.QUERY_QUOTA
    assert module._quota_for(module.QUERY_ENDPOINT) == module.QUERY_QUOTA
