import json
from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from google.auth import exceptions as auth_exceptions
import port_ocean.context.ocean as ocean_module
import pytest
from port_ocean.context.ocean import PortOceanContext, initialize_port_ocean_context
from port_ocean.core.models import (
    ActionRun,
    IntegrationActionInvocationPayload,
    RunStatus,
)
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

ACTION = "send_agent_message"
ENGINE = "projects/308151239094/locations/us-east1/reasoningEngines/4908008800159531008"


# The three engines in external-a2a-agents, as `GET …/reasoningEngines/{id}` returns them.
def method(name: str, api_mode: str, *properties: str) -> dict[str, Any]:
    """A class method as the engine publishes it. `parameters` is present on every live method,
    and is what says whether a message can be sent through it."""
    return {
        "name": name,
        "api_mode": api_mode,
        "parameters": {"properties": {p: {"type": "string"} for p in properties}},
    }


ADK_ENGINE = {
    "spec": {
        "agentFramework": "google-adk",
        "classMethods": [
            method("get_session", "", "user_id", "session_id"),
            method("create_session", "", "user_id", "session_id", "state"),
            method("delete_session", "", "user_id", "session_id"),
            method("async_stream_query", "async_stream", "message", "user_id"),
            method("stream_query", "stream", "message", "user_id"),
            # Streams, but takes a single `request_json` rather than a message.
            method("streaming_agent_run_with_events", "async_stream", "request_json"),
        ],
    }
}
A2A_ENGINE = {
    "spec": {
        "agentFramework": "custom",
        "classMethods": [
            method("on_message_send", "a2a_extension"),
            method("register_feedback", "", "feedback"),
        ],
    }
}
SILENT_ENGINE = {"spec": {"agentFramework": "google-adk"}}

# Not one of the three: an engine that takes a message but keeps no session to read a reply from.
STREAM_ONLY_ENGINE = {
    "spec": {
        "agentFramework": "custom",
        "classMethods": [method("stream_query", "stream", "message", "user_id")],
    }
}


@pytest.fixture(autouse=True)
def mock_ocean_context() -> Generator[None, None, None]:
    mock_app = MagicMock()
    mock_app.config.integration.config = {"search_all_resources_per_minute_quota": 100}
    mock_app.cache_provider = AsyncMock()
    mock_app.cache_provider.get.return_value = None
    initialize_port_ocean_context(mock_app)
    yield
    ocean_module._port_ocean = PortOceanContext(None)


@pytest.fixture
def module(mock_ocean_context: None) -> Any:
    """gcp_core modules read ocean.integration_config at import time, so the import has
    to follow the context fixture."""
    import gcp_core.actions.send_agent_message_executor

    return gcp_core.actions.send_agent_message_executor


@pytest.fixture
def port_client() -> MagicMock:
    client = MagicMock()
    client.post_run_log = AsyncMock()
    client.report_run_completed = AsyncMock()
    return client


def make_run(**execution_properties: Any) -> ActionRun:
    return ActionRun(
        id="run-123",
        status=RunStatus.IN_PROGRESS,
        action=ActionRun.Action(identifier=ACTION),
        payload=IntegrationActionInvocationPayload(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationActionType=ACTION,
            integrationActionExecutionProperties=execution_properties,
        ),
    )


def error_response(body: Any, status_code: int = 404) -> httpx.Response:
    return httpx.Response(
        status_code, json=body, request=httpx.Request("GET", "https://x")
    )


def http_error(body: Any, status_code: int = 404) -> httpx.HTTPStatusError:
    response = error_response(body, status_code)
    return httpx.HTTPStatusError("boom", request=response.request, response=response)


async def run_executor(
    module: Any,
    port_client: MagicMock,
    run: ActionRun,
    engine: dict[str, Any] | Exception,
    send: Any = None,
    send_body: Any = None,
) -> MagicMock:
    read = (
        AsyncMock(side_effect=engine)
        if isinstance(engine, Exception)
        else AsyncMock(return_value=engine)
    )
    send_mock = (
        AsyncMock(side_effect=send) if send else AsyncMock(return_value=send_body)
    )
    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", read),
        patch.object(module, "send_message", send_mock),
        patch.object(module, "read_session", AsyncMock(return_value={"id": "sess-1"})),
        patch.object(module.cloud_platform_token, "get", AsyncMock(return_value="tok")),
    ):
        mock_ocean.port_client = port_client
        await module.SendAgentMessageExecutor().execute(run)
    return send_mock


async def test_streaming_engine_uses_stream_query(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello")

    send = await run_executor(module, port_client, run, ADK_ENGINE)

    name, endpoint, payload, token, _ = send.await_args.args
    assert name == ENGINE
    assert endpoint == ":streamQuery"
    assert payload == {
        "classMethod": "stream_query",
        "input": {"message": "hello", "user_id": "run-123"},
    }
    assert token == "tok"
    port_client.report_run_completed.assert_awaited_once_with(
        run,
        success=True,
        message=f"Message sent to {ENGINE} via stream_query",
        status_label="Message sent",
    )


async def test_a2a_engine_uses_message_send(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello")

    send = await run_executor(
        module,
        port_client,
        run,
        A2A_ENGINE,
        send_body={
            "task": {"id": "task-1", "status": {"state": "TASK_STATE_SUBMITTED"}}
        },
    )

    _, endpoint, payload, *_ = send.await_args.args
    assert endpoint == "/a2a/v1/message:send"
    # Measured against the live endpoint: `content` rather than `parts`, and the enum form of
    # `role`. A body using the schema's spelling reaches the agent and fails inside it.
    assert payload["message"]["role"] == "ROLE_USER"
    assert payload["message"]["content"] == [{"text": "hello"}]
    assert payload["message"]["messageId"]
    port_client.report_run_completed.assert_awaited_once_with(
        run,
        success=True,
        message=(
            f"Message delivered to {ENGINE} via A2A, task task-1 (TASK_STATE_SUBMITTED)"
        ),
        status_label="Message sent",
    )


async def test_a2a_is_chosen_by_api_mode_literal(module: Any) -> None:
    """Pinned: routing turns on this exact value, and a rename would otherwise send every A2A
    agent down the streaming path."""
    assert module.A2A_API_MODE == "a2a_extension"
    assert module.STREAMING_API_MODES == frozenset({"stream", "async_stream"})


async def test_session_is_passed_through_with_its_user(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        agentRuntime=ENGINE, message="hello", sessionId="sess-1", userId="someone"
    )

    send = await run_executor(module, port_client, run, ADK_ENGINE)

    _, _, payload, *_ = send.await_args.args
    assert payload["input"] == {
        "message": "hello",
        "user_id": "someone",
        "session_id": "sess-1",
    }
    assert (
        "session sess-1"
        in port_client.report_run_completed.await_args.kwargs["message"]
    )


async def test_engine_publishing_nothing_is_refused(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, SILENT_ENGINE)

    assert "publishes: nothing" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


async def test_session_is_refused_on_a2a(module: Any, port_client: MagicMock) -> None:
    run = make_run(
        agentRuntime=ENGINE, message="hello", sessionId="sess-1", userId="someone"
    )

    with pytest.raises(module.SessionNotSupportedError):
        await run_executor(module, port_client, run, A2A_ENGINE)


async def test_override_must_accept_a_message(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello", classMethod="get_session")

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, ADK_ENGINE)

    assert "is not one a message can be sent through" in str(error.value)


async def test_override_must_be_published(module: Any, port_client: MagicMock) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello", classMethod="invent_me")

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, ADK_ENGINE)

    assert "publishes no method named 'invent_me'" in str(error.value)


async def test_override_selects_a_published_streaming_method(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        agentRuntime=ENGINE, message="hello", classMethod="async_stream_query"
    )

    send = await run_executor(module, port_client, run, ADK_ENGINE)

    _, _, payload, *_ = send.await_args.args
    assert payload["classMethod"] == "async_stream_query"


async def test_missing_token_is_a_typed_failure(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello")

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module.cloud_platform_token, "get", AsyncMock(return_value=None)),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.MissingAccessTokenError):
            await module.SendAgentMessageExecutor().execute(run)


async def test_read_failure_surfaces_the_object_shaped_error(
    module: Any, port_client: MagicMock
) -> None:
    body = {"error": {"code": 404, "message": "The ReasoningEngine does not exist."}}
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.SendAgentMessageError) as error:
        await run_executor(module, port_client, run, http_error(body))

    assert "The ReasoningEngine does not exist." in str(error.value)


async def test_send_failure_surfaces_the_list_shaped_error(
    module: Any, port_client: MagicMock
) -> None:
    body = [{"error": {"code": 404, "message": "Default method `query` not found."}}]
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.SendAgentMessageError) as error:
        await run_executor(module, port_client, run, ADK_ENGINE, send=http_error(body))

    # The parsed message, not the raw body: a list that is not unwrapped would still reach Port
    # through the text fallback, carrying the JSON around it.
    assert str(error.value).endswith("Default method `query` not found.")
    assert "[{" not in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


@pytest.mark.parametrize(
    "properties",
    [
        pytest.param({"message": "hello"}, id="no agentRuntime"),
        pytest.param({"agentRuntime": ENGINE}, id="no message"),
        pytest.param({"agentRuntime": ENGINE, "message": ""}, id="empty message"),
        pytest.param(
            {"agentRuntime": "4908008800159531008", "message": "hello"},
            id="bare engine id",
        ),
        pytest.param(
            {"agentRuntime": ENGINE, "message": "hello", "sessionId": "sess-1"},
            id="session without user",
        ),
    ],
)
async def test_invalid_inputs_fail_before_any_call(
    module: Any, port_client: MagicMock, properties: dict[str, Any]
) -> None:
    run = make_run(**properties)
    read = AsyncMock()

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", read),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(InvalidActionParametersError):
            await module.SendAgentMessageExecutor().execute(run)

    read.assert_not_awaited()


async def test_partition_key_follows_the_session(module: Any) -> None:
    executor = module.SendAgentMessageExecutor()

    with_session = make_run(agentRuntime=ENGINE, message="x", sessionId="sess-1")
    without = make_run(agentRuntime=ENGINE, message="x")

    assert await executor._get_partition_key(with_session) == "sess-1"
    assert await executor._get_partition_key(without) is None


# As `a2a/v1/message:send` answered on 2026-12-18, trimmed to the fields the run reports.
A2A_TASK_BODY = {
    "task": {
        "id": "d2deb0a1-e83c-43c3-bc2d-73036cabbaa3",
        "contextId": "621b25b1-51b6-4a02-8568-2a91ee84448a",
        "status": {"state": "TASK_STATE_SUBMITTED"},
    }
}


async def test_a2a_run_reports_the_task_it_was_given(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello")

    await run_executor(module, port_client, run, A2A_ENGINE, send_body=A2A_TASK_BODY)

    message = port_client.report_run_completed.await_args.kwargs["message"]
    assert "task d2deb0a1-e83c-43c3-bc2d-73036cabbaa3" in message
    assert "TASK_STATE_SUBMITTED" in message


async def test_a_bodyless_send_reports_delivery_alone(
    module: Any, port_client: MagicMock
) -> None:
    """The streaming endpoint answers with nothing, so there is no task to name."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    await run_executor(module, port_client, run, ADK_ENGINE, send_body=None)

    # An empty 200 is indistinguishable from a real fire-and-forget success, so the run says
    # what it knows — sent — rather than claiming delivery.
    assert (
        port_client.report_run_completed.await_args.kwargs["message"]
        == f"Message sent to {ENGINE} via stream_query"
    )


def task_body(state: str, text: str | None = None) -> dict[str, Any]:
    """A task as `tasks/get` answers, which returns it unwrapped where the send wraps it."""
    status: dict[str, Any] = {"state": state}
    if text is not None:
        status["message"] = {"role": "ROLE_AGENT", "content": [{"text": text}]}
    return {"id": "task-1", "contextId": "ctx-1", "status": status}


async def run_with_wait(
    module: Any,
    port_client: MagicMock,
    run: ActionRun,
    engine: dict[str, Any],
    reads: list[Any],
) -> MagicMock:
    """`reads` scripts successive `tasks/get` answers."""
    read_task = AsyncMock(side_effect=reads)
    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=engine)),
        patch.object(
            module, "send_message", AsyncMock(return_value={"task": {"id": "task-1"}})
        ),
        patch.object(module, "read_task", read_task),
        patch.object(module.asyncio, "sleep", AsyncMock()),
        patch.object(module.cloud_platform_token, "get", AsyncMock(return_value="tok")),
    ):
        mock_ocean.port_client = port_client
        await module.SendAgentMessageExecutor().execute(run)
    return read_task


async def test_wait_reports_the_completed_task(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    reads = await run_with_wait(
        module,
        port_client,
        run,
        A2A_ENGINE,
        [
            task_body("TASK_STATE_SUBMITTED"),
            task_body("TASK_STATE_WORKING"),
            task_body("TASK_STATE_COMPLETED", "all done"),
        ],
    )

    assert reads.await_count == 3
    message = port_client.report_run_completed.await_args.kwargs["message"]
    assert "task-1" in message and "all done" in message
    assert (
        port_client.report_run_completed.await_args.kwargs["status_label"]
        == "Agent finished"
    )


@pytest.mark.parametrize(
    "state,label",
    [
        pytest.param("TASK_STATE_FAILED", "Agent failed", id="failed"),
        pytest.param("TASK_STATE_CANCELED", "Agent failed", id="cancelled"),
        pytest.param("TASK_STATE_REJECTED", "Agent failed", id="rejected"),
        pytest.param(
            "TASK_STATE_INPUT_REQUIRED", "Input required", id="input required"
        ),
        pytest.param("TASK_STATE_AUTH_REQUIRED", "Input required", id="auth required"),
    ],
)
async def test_wait_raises_on_any_state_but_completed(
    module: Any, port_client: MagicMock, state: str, label: str
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    with pytest.raises(module.AgentTaskFailedError) as error:
        await run_with_wait(
            module, port_client, run, A2A_ENGINE, [task_body(state, "why it stopped")]
        )

    assert state in str(error.value)
    assert "why it stopped" in str(error.value)
    assert error.value.status_label == label
    port_client.report_run_completed.assert_not_awaited()


async def test_wait_times_out_rather_than_settling_on_an_unknown_state(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    with patch.object(module, "MAX_POLL_ATTEMPTS", 3):
        with pytest.raises(module.AgentTaskTimedOutError):
            await run_with_wait(
                module,
                port_client,
                run,
                A2A_ENGINE,
                [task_body("STATE_UNSPECIFIED")] * 3,
            )


async def test_wait_is_refused_before_the_send_where_a_reply_has_nowhere_to_land(
    module: Any, port_client: MagicMock
) -> None:
    """The streaming endpoint answers with nothing, so the reply is read from a session instead.
    An engine that opens none is refused before it is given the message, not after."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    send = AsyncMock(return_value=None)
    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=STREAM_ONLY_ENGINE)),
        patch.object(module, "send_message", send),
        patch.object(module.cloud_platform_token, "get", AsyncMock(return_value="tok")),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.WaitNotSupportedError) as error:
            await module.SendAgentMessageExecutor().execute(run)

    assert "create_session" in str(error.value)
    send.assert_not_awaited()
    port_client.report_run_completed.assert_not_awaited()


async def test_a_blip_mid_wait_costs_one_attempt_not_the_run(
    module: Any, port_client: MagicMock
) -> None:
    """The task is unaffected by our inability to read it, so a failed reading is retried."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    reads = await run_with_wait(
        module,
        port_client,
        run,
        A2A_ENGINE,
        [
            httpx.ReadTimeout("blip"),
            http_error({"error": {"code": 500, "message": "upstream"}}, 500),
            task_body("TASK_STATE_COMPLETED", "done"),
        ],
    )

    assert reads.await_count == 3
    assert (
        port_client.report_run_completed.await_args.kwargs["status_label"]
        == "Agent finished"
    )


# Verbatim from `:streamQuery` with `async_stream_query` on 2026-12-18: HTTP 200, 480 bytes, with
# the failure flat at the top level and no `error` wrapper.
STREAM_QUERY_200_ERROR = {
    "code": 404,
    "message": (
        "404 NOT_FOUND. {'error': {'code': 404, 'message': 'Publisher model "
        "`projects/external-a2a-agents/locations/global/publishers/google/models/"
        "gemini-flash-latest` was not found or your project does not have access to it."
    ),
}


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(STREAM_QUERY_200_ERROR, id="flat, as streamQuery returns it"),
        pytest.param(
            {"error": {"code": 404, "message": "model not found"}}, id="wrapped"
        ),
    ],
)
async def test_an_error_inside_a_successful_send_is_not_delivery(
    module: Any, port_client: MagicMock, body: dict[str, Any]
) -> None:
    """A 2xx means the send was accepted. `raise_for_status` never fires on one, so the body is
    what decides whether the message actually reached the agent."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.SendAgentMessageError) as error:
        await run_executor(module, port_client, run, A2A_ENGINE, send_body=body)

    assert "404" in str(error.value) or "not found" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


async def test_a_refused_send_is_not_blamed_on_the_transport(
    module: Any, port_client: MagicMock
) -> None:
    """With waitForCompletion the same body must report the refusal, not "carries no task"."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    with pytest.raises(module.SendAgentMessageError):
        await run_executor(
            module, port_client, run, A2A_ENGINE, send_body=STREAM_QUERY_200_ERROR
        )


async def test_a_streaming_method_that_takes_no_message_is_not_chosen(
    module: Any, port_client: MagicMock
) -> None:
    """`streaming_agent_run_with_events` streams but takes a single `request_json`, so the body
    this action builds would not fit it."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    send = await run_executor(module, port_client, run, ADK_ENGINE)

    _, _, payload, *_ = send.await_args.args
    assert payload["classMethod"] == "stream_query"


async def test_an_override_naming_it_is_refused(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        agentRuntime=ENGINE,
        message="hello",
        classMethod="streaming_agent_run_with_events",
    )

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, ADK_ENGINE)

    assert "is not one a message can be sent through" in str(error.value)


async def test_a_non_adk_streaming_method_is_reached_on_its_own_name(
    module: Any, port_client: MagicMock
) -> None:
    """The preference list only orders ADK's names; anything else that streams and takes a
    message is still usable."""
    engine = {
        "spec": {
            "agentFramework": "custom",
            "classMethods": [method("converse", "stream", "message", "user_id")],
        }
    }
    run = make_run(agentRuntime=ENGINE, message="hello")

    send = await run_executor(module, port_client, run, engine)

    _, _, payload, *_ = send.await_args.args
    assert payload["classMethod"] == "converse"


async def test_a_non_json_streaming_body_is_not_a_failed_send(
    module: Any, port_client: MagicMock
) -> None:
    """`:streamQuery` answers with `GoogleApiHttpBody`, which need not be JSON. The client reads
    that as no body, so the run reports what it knows rather than raising."""
    import gcp_core.actions.agent_runtime as runtime

    response = MagicMock(spec=httpx.Response)
    response.content = b"not json\nnot json either"
    response.json.side_effect = json.JSONDecodeError("nope", "doc", 0)

    with patch(
        "gcp_core.actions.agent_runtime.http_async_client.post",
        AsyncMock(return_value=response),
    ):
        assert (
            await runtime.send_message(ENGINE, ":streamQuery", {}, "tok", 10.0) is None
        )


@pytest.mark.parametrize(
    "location",
    [
        pytest.param("evil.example.com?", id="query ends the host"),
        pytest.param("evil.example.com#", id="fragment ends the host"),
        pytest.param("x@evil.example.com", id="userinfo replaces the host"),
        pytest.param("us east1", id="space"),
        pytest.param("US-EAST1", id="uppercase"),
    ],
)
async def test_a_location_cannot_redirect_the_request_host(
    module: Any, port_client: MagicMock, location: str
) -> None:
    """The location is interpolated into the host, so anything outside GCP's own character set is
    refused before a bearer token is sent anywhere."""
    run = make_run(
        agentRuntime=f"projects/p/locations/{location}/reasoningEngines/e",
        message="hello",
    )
    read = AsyncMock()

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", read),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(InvalidActionParametersError):
            await module.SendAgentMessageExecutor().execute(run)

    read.assert_not_awaited()


@pytest.mark.parametrize("status", [401, 403, 404])
async def test_a_read_that_cannot_succeed_later_is_raised_not_retried(
    module: Any, port_client: MagicMock, status: int
) -> None:
    """Spending the poll budget on a refusal would report it as the agent timing out."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    with pytest.raises(module.SendAgentMessageError):
        await run_with_wait(
            module,
            port_client,
            run,
            A2A_ENGINE,
            [http_error({"error": {"code": status, "message": "nope"}}, status)],
        )


async def test_a_send_cut_off_before_an_answer_is_reported_unknown(
    module: Any, port_client: MagicMock
) -> None:
    """A timeout may still have delivered the message, so a retry would invoke the agent twice."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.SendAgentMessageIndeterminateError) as error:
        await run_executor(
            module, port_client, run, A2A_ENGINE, send=httpx.ReadTimeout("slow")
        )

    assert "unknown" in str(error.value)
    assert error.value.status_label == "Outcome unknown"
    port_client.report_run_completed.assert_not_awaited()


async def test_each_poll_takes_a_fresh_token(
    module: Any, port_client: MagicMock
) -> None:
    """A wait can outlive the token it started with, so the credential is read per attempt."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)
    get_token = AsyncMock(return_value="tok")

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=A2A_ENGINE)),
        patch.object(
            module, "send_message", AsyncMock(return_value={"task": {"id": "task-1"}})
        ),
        patch.object(
            module,
            "read_task",
            AsyncMock(
                side_effect=[
                    task_body("TASK_STATE_WORKING"),
                    task_body("TASK_STATE_COMPLETED"),
                ]
            ),
        ),
        patch.object(module.asyncio, "sleep", AsyncMock()),
        patch.object(module.cloud_platform_token, "get", get_token),
    ):
        mock_ocean.port_client = port_client
        await module.SendAgentMessageExecutor().execute(run)

    # once for the engine read and send, then once per poll
    assert get_token.await_count == 3


async def test_an_error_body_without_a_message_is_truncated(module: Any) -> None:
    """An upstream body is third-party text, and nothing truncates it on the way to Port."""
    from gcp_core.actions.exceptions import MAX_DETAIL_CHARS, SendAgentMessageError

    response = httpx.Response(
        502, text="x" * 5000, request=httpx.Request("GET", "https://x")
    )

    error = SendAgentMessageError.from_response(response, "Could not read it")

    assert len(str(error)) < MAX_DETAIL_CHARS + 100


async def test_a_task_without_an_id_does_not_fail_a_delivered_message(
    module: Any, port_client: MagicMock
) -> None:
    """The summary runs after a successful send, so it must not be what fails the run."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    await run_executor(module, port_client, run, A2A_ENGINE, send_body={"task": {}})

    assert port_client.report_run_completed.await_args.kwargs["success"] is True


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.ConnectError("no route"), id="connect"),
        pytest.param(httpx.ReadTimeout("slow"), id="read timeout"),
    ],
)
async def test_an_unreachable_engine_is_reported_not_raised_raw(
    module: Any, port_client: MagicMock, failure: Exception
) -> None:
    """Anything a customer can cause gets a typed error, so Port shows the reason rather than
    `Failed to execute run` and a stack trace."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.SendAgentMessageError):
        await run_executor(module, port_client, run, failure)


@pytest.mark.parametrize(
    "name",
    [
        pytest.param(
            "projects/p/locations/evil.example.com?/reasoningEngines/e", id="host"
        ),
        pytest.param("projects/p/reasoningEngines/e", id="too few segments"),
    ],
)
async def test_the_client_refuses_to_build_a_host_from_an_unchecked_name(
    name: str,
) -> None:
    """The check lives beside the interpolation, so a caller that skips the input model cannot
    redirect the request or crash on an index."""
    import gcp_core.actions.agent_runtime as runtime

    with pytest.raises(ValueError):
        await runtime.read_engine(name, "tok")


async def test_a_non_json_engine_body_is_reported_not_raised_raw(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.SendAgentMessageError) as error:
        await run_executor(
            module, port_client, run, json.JSONDecodeError("nope", "doc", 0)
        )

    assert "not JSON" in str(error.value)


def event(
    author: str,
    text: str | None = None,
    *,
    complete: bool | None = None,
    partial: bool | None = None,
    interrupted: bool | None = None,
    error: str | None = None,
    timestamp: str = "2026-12-18T19:59:13.713800Z",
) -> dict[str, Any]:
    """An event as `sessions.events.list` answers it, where the stream flags sit under
    `eventMetadata` and a failure is reported beside the content rather than as a state.
    """
    metadata: dict[str, Any] = {}
    if complete is not None:
        metadata["turnComplete"] = complete
    if partial is not None:
        metadata["partial"] = partial
    if interrupted is not None:
        metadata["interrupted"] = interrupted

    body: dict[str, Any] = {
        "name": f"{ENGINE}/sessions/session-1/events/1",
        "author": author,
        "timestamp": timestamp,
        "eventMetadata": metadata,
    }
    if text is not None:
        body["content"] = {"role": "model", "parts": [{"text": text}]}
    if error is not None:
        body["errorMessage"] = error
    return body


def tool_event(
    author: str, *, call: str | None = None, response: str | None = None
) -> dict[str, Any]:
    """Tool traffic as the runtime stores it: an agent-authored event whose parts carry a call or
    its response in place of text."""
    part = (
        {"functionCall": {"name": call}}
        if call
        else {"functionResponse": {"name": response}}
    )
    return {
        "name": f"{ENGINE}/sessions/session-1/events/2",
        "author": author,
        "timestamp": "2026-12-18T19:59:14.000000Z",
        "eventMetadata": {},
        "content": {"role": "model", "parts": [part]},
    }


async def run_with_turn(
    module: Any,
    port_client: MagicMock,
    run: ActionRun,
    engine: dict[str, Any],
    reads: list[Any],
    opened: str | None = "session-1",
    baseline: list[Any] | None = None,
    send: Any = None,
) -> tuple[MagicMock, MagicMock, MagicMock, MagicMock]:
    """`reads` scripts the polls. `baseline` is what the one read before the send answers, which a
    session opened by the run has nothing in. Returns the listing, send, open and delete mocks.
    """
    read_events = AsyncMock(side_effect=[baseline or []] + reads)
    send_mock = AsyncMock(side_effect=send) if send else AsyncMock(return_value=None)
    open_session = AsyncMock(return_value=opened)
    drop_session = AsyncMock()
    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=engine)),
        patch.object(module, "send_message", send_mock),
        patch.object(module, "create_session", open_session),
        patch.object(module, "delete_session", drop_session),
        patch.object(
            module, "read_session", AsyncMock(return_value={"id": "session-9"})
        ),
        patch.object(module, "read_session_events", read_events),
        patch.object(module.asyncio, "sleep", AsyncMock()),
        patch.object(module.cloud_platform_token, "get", AsyncMock(return_value="tok")),
    ):
        mock_ocean.port_client = port_client
        await module.SendAgentMessageExecutor().execute(run)
    return read_events, send_mock, open_session, drop_session


async def test_a_streaming_wait_opens_a_session_and_reports_the_reply(
    module: Any, port_client: MagicMock
) -> None:
    """The send answers with nothing, so the session opened here is where the reply is read."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    _, send, opened, _ = await run_with_turn(
        module,
        port_client,
        run,
        ADK_ENGINE,
        [[event("my-agent", "the answer", complete=True)]],
    )

    opened.assert_awaited_once()
    assert send.await_args.args[2]["input"]["session_id"] == "session-1"
    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert "the answer" in completed["message"]
    assert completed["status_label"] == "Agent finished"


async def test_a_named_session_is_read_from_its_newest_event_on(
    module: Any, port_client: MagicMock
) -> None:
    """A conversation already holds turns, and an older one must not pass for this reply."""
    run = make_run(
        agentRuntime=ENGINE,
        message="hello",
        sessionId="session-9",
        userId="someone",
        waitForCompletion=True,
    )

    reads, _, opened, _ = await run_with_turn(
        module,
        port_client,
        run,
        ADK_ENGINE,
        [[event("my-agent", "the answer", complete=True)]],
        baseline=[event("user", "an older turn", timestamp="2026-12-01T00:00:00Z")],
    )

    opened.assert_not_awaited()
    # The first read takes the baseline; every later one is bounded by it.
    assert reads.await_args_list[0].args[3] is None
    assert reads.await_args_list[1].args[3] == "2026-12-01T00:00:00Z"


async def test_a_partial_chunk_is_not_the_end_of_a_turn(
    module: Any, port_client: MagicMock
) -> None:
    """`partial` marks a chunk of an unfinished stream, so the run keeps waiting through one."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    reads, _, _, _ = await run_with_turn(
        module,
        port_client,
        run,
        ADK_ENGINE,
        [
            [event("my-agent", "half a th", partial=True)],
            [
                event("my-agent", "the whole answer", complete=True),
                event("my-agent", partial=True),
            ],
        ],
    )

    # One read before the send, then the two polls this scripts.
    assert reads.await_count == 3
    assert (
        "the whole answer"
        in port_client.report_run_completed.await_args.kwargs["message"]
    )


async def test_the_callers_own_message_is_not_read_as_the_reply(
    module: Any, port_client: MagicMock
) -> None:
    """The send appends the caller's own turn first, which is not an answer to itself."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    reads, _, _, _ = await run_with_turn(
        module,
        port_client,
        run,
        ADK_ENGINE,
        [
            [event("user", "hello")],
            [event("my-agent", "the answer", complete=True), event("user")],
        ],
    )

    # One read before the send, then the two polls this scripts.
    assert reads.await_count == 3
    assert "the answer" in port_client.report_run_completed.await_args.kwargs["message"]


async def test_an_error_on_the_event_fails_the_run(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    with pytest.raises(module.AgentTaskFailedError) as error:
        await run_with_turn(
            module,
            port_client,
            run,
            ADK_ENGINE,
            [[event("my-agent", error="the model was not found")]],
        )

    assert "the model was not found" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


async def test_an_interrupted_turn_is_not_reported_as_an_answer(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    with pytest.raises(module.AgentTaskFailedError) as error:
        await run_with_turn(
            module,
            port_client,
            run,
            ADK_ENGINE,
            [[event("my-agent", "half of it", interrupted=True)]],
        )

    assert "interrupted" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


async def test_a_silent_agent_times_out_rather_than_passing_for_an_answer(
    module: Any, port_client: MagicMock
) -> None:
    """An agent that cannot answer records nothing at all, which is what this measured on the
    probe engine: the message is appended and no reply ever follows."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    with patch.object(module, "MAX_POLL_ATTEMPTS", 3):
        with pytest.raises(module.AgentTaskTimedOutError) as error:
            await run_with_turn(module, port_client, run, ADK_ENGINE, [[], [], []])

    assert "session-1" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.ConnectTimeout("no answer"), id="connect timeout"),
        pytest.param(httpx.PoolTimeout("no connection"), id="pool"),
        pytest.param(httpx.ConnectError("no route"), id="connect"),
    ],
)
async def test_a_send_that_never_left_is_a_failure_not_an_unknown_outcome(
    module: Any, port_client: MagicMock, failure: Exception
) -> None:
    """Both are raised before the request leaves, so the agent was never given the message."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.SendAgentMessageError) as error:
        await run_executor(module, port_client, run, A2A_ENGINE, send=failure)

    assert not isinstance(error.value, module.SendAgentMessageIndeterminateError)


async def test_an_a2a_send_without_a_task_cannot_report_an_outcome(
    module: Any, port_client: MagicMock
) -> None:
    """A2A answers with a task. One that does not is an anomaly, not a transport that cannot
    wait, and the message was still accepted."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    with pytest.raises(module.SendAgentMessageIndeterminateError) as error:
        await run_executor(module, port_client, run, A2A_ENGINE, send_body={})

    assert "no task" in str(error.value)
    assert error.value.status_label == "Outcome unknown"


async def test_a_session_id_cannot_walk_the_request_path(
    module: Any, port_client: MagicMock
) -> None:
    """The id reaches the request path, so it is checked where agentRuntime is."""
    run = make_run(
        agentRuntime=ENGINE,
        message="hello",
        sessionId="../sessions/x",
        userId="someone",
    )

    with pytest.raises(InvalidActionParametersError):
        await run_executor(module, port_client, run, ADK_ENGINE)


async def test_an_a2a_method_cannot_be_named_as_the_class_method(
    module: Any, port_client: MagicMock
) -> None:
    """One endpoint serves every A2A method an engine publishes, so a name would be accepted and
    then play no part in where the message went."""
    run = make_run(
        agentRuntime=ENGINE,
        message="hello",
        classMethod="handle_authenticated_agent_card",
    )
    engine = {
        "spec": {
            "agentFramework": "custom",
            "classMethods": [
                method("on_message_send", "a2a_extension"),
                method("handle_authenticated_agent_card", "a2a_extension"),
            ],
        }
    }

    send = AsyncMock(return_value=None)
    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=engine)),
        patch.object(module, "send_message", send),
        patch.object(module.cloud_platform_token, "get", AsyncMock(return_value="tok")),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.AgentNotTriggerableError):
            await module.SendAgentMessageExecutor().execute(run)

    send.assert_not_awaited()


async def test_the_timeout_reports_the_time_it_actually_waited(
    module: Any, port_client: MagicMock
) -> None:
    """Each poll is a GET through the retrying transport, so the elapsed time is not the poll
    budget multiplied out."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    with patch.object(module, "MAX_POLL_ATTEMPTS", 2):
        with pytest.raises(module.AgentTaskTimedOutError) as error:
            await run_with_wait(
                module,
                port_client,
                run,
                A2A_ENGINE,
                [task_body("TASK_STATE_WORKING")] * 2,
            )

    # asyncio.sleep is patched out, so a budget-derived figure would read 10s here.
    assert "after 0s" in str(error.value)


async def test_a_session_opened_for_one_run_is_dropped_after_it(
    module: Any, port_client: MagicMock
) -> None:
    """Nothing can continue a session opened under a run id, and the engine's own expiry is a year
    out, so the run that opened it drops it."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    _, _, _, dropped = await run_with_turn(
        module,
        port_client,
        run,
        ADK_ENGINE,
        [[event("my-agent", "the answer", complete=True)]],
    )

    assert dropped.await_args.args[2:4] == ("session-1", "run-123")


async def test_a_session_the_caller_can_address_is_left_alone(
    module: Any, port_client: MagicMock
) -> None:
    """A userId the caller chose can present the session again, so it is theirs to keep."""
    run = make_run(
        agentRuntime=ENGINE, message="hello", userId="someone", waitForCompletion=True
    )

    _, _, opened, dropped = await run_with_turn(
        module,
        port_client,
        run,
        ADK_ENGINE,
        [[event("my-agent", "the answer", complete=True)]],
    )

    opened.assert_awaited_once()
    dropped.assert_not_awaited()


async def test_the_session_is_dropped_even_when_the_wait_fails(
    module: Any, port_client: MagicMock
) -> None:
    """The run ends either way, and a session left behind outlives it by a year."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)
    drop_session = AsyncMock()

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=ADK_ENGINE)),
        patch.object(module, "send_message", AsyncMock(return_value=None)),
        patch.object(module, "create_session", AsyncMock(return_value="session-1")),
        patch.object(module, "delete_session", drop_session),
        patch.object(
            module,
            "read_session_events",
            AsyncMock(
                return_value=[event("my-agent", error="the model was not found")]
            ),
        ),
        patch.object(module.asyncio, "sleep", AsyncMock()),
        patch.object(module.cloud_platform_token, "get", AsyncMock(return_value="tok")),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.AgentTaskFailedError):
            await module.SendAgentMessageExecutor().execute(run)

    drop_session.assert_awaited_once()


async def test_a_failed_cleanup_does_not_fail_a_delivered_message(
    module: Any, port_client: MagicMock
) -> None:
    """The message was sent and the reply already reported, so tidying up must not undo that."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=ADK_ENGINE)),
        patch.object(module, "send_message", AsyncMock(return_value=None)),
        patch.object(module, "create_session", AsyncMock(return_value="session-1")),
        patch.object(
            module,
            "delete_session",
            AsyncMock(side_effect=httpx.ConnectError("gone")),
        ),
        patch.object(
            module,
            "read_session_events",
            AsyncMock(return_value=[event("my-agent", "the answer", complete=True)]),
        ),
        patch.object(module.asyncio, "sleep", AsyncMock()),
        patch.object(module.cloud_platform_token, "get", AsyncMock(return_value="tok")),
    ):
        mock_ocean.port_client = port_client
        await module.SendAgentMessageExecutor().execute(run)

    assert port_client.report_run_completed.await_args.kwargs["success"] is True


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(
            auth_exceptions.TransportError("no metadata server"), id="transport"
        ),
        pytest.param(
            auth_exceptions.RefreshError("the token endpoint answered 503"),
            id="refresh",
        ),
    ],
)
async def test_a_credential_failure_before_the_send_is_typed_not_raised_raw(
    module: Any, port_client: MagicMock, failure: Exception
) -> None:
    """The first credential of every run is fetched before anything else, and neither half of a
    credential failure descends from the other, so both are typed where the token is read.
    """
    run = make_run(agentRuntime=ENGINE, message="hello")
    send = AsyncMock(return_value=None)

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=ADK_ENGINE)),
        patch.object(module, "send_message", send),
        patch.object(
            module.cloud_platform_token, "get", AsyncMock(side_effect=failure)
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.AccessTokenError) as error:
            await module.SendAgentMessageExecutor().execute(run)

    assert error.value.status_label == "Credentials unavailable"
    send.assert_not_awaited()
    port_client.report_run_completed.assert_not_awaited()


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(
            auth_exceptions.TransportError("no metadata server"), id="transport"
        ),
        pytest.param(
            auth_exceptions.RefreshError("the token endpoint answered 503"),
            id="refresh",
        ),
    ],
)
async def test_a_credential_blip_mid_wait_costs_one_attempt_not_the_run(
    module: Any, port_client: MagicMock, failure: Exception
) -> None:
    """The message is already sent by then, so losing the credential for one attempt must not lose
    the agent's outcome."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)
    # The run's own token, then one attempt that cannot read it, then an attempt that can.
    tokens = AsyncMock(side_effect=["tok", failure, "tok"])
    read_task = AsyncMock(return_value=task_body("TASK_STATE_COMPLETED", "done"))

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=A2A_ENGINE)),
        patch.object(
            module, "send_message", AsyncMock(return_value={"task": {"id": "task-1"}})
        ),
        patch.object(module, "read_task", read_task),
        patch.object(module.asyncio, "sleep", AsyncMock()),
        patch.object(module.cloud_platform_token, "get", tokens),
    ):
        mock_ocean.port_client = port_client
        await module.SendAgentMessageExecutor().execute(run)

    assert tokens.await_count == 3
    assert read_task.await_count == 1
    assert port_client.report_run_completed.await_args.kwargs["success"] is True


async def test_a_credential_that_yields_nothing_is_not_retried_for_the_whole_wait(
    module: Any, port_client: MagicMock
) -> None:
    """No token at all is permanent, so spending the poll budget on it would report a broken
    install as the agent timing out."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=A2A_ENGINE)),
        patch.object(
            module, "send_message", AsyncMock(return_value={"task": {"id": "task-1"}})
        ),
        patch.object(module, "read_task", AsyncMock()),
        patch.object(module.asyncio, "sleep", AsyncMock()),
        patch.object(
            module.cloud_platform_token, "get", AsyncMock(side_effect=["tok", None])
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.MissingAccessTokenError):
            await module.SendAgentMessageExecutor().execute(run)


async def test_a_session_the_user_cannot_address_is_refused_before_the_send(
    module: Any, port_client: MagicMock
) -> None:
    """Measured: a send naming another user's session answers 200 with an empty body and the turn
    lands in no session either of them can read, so the run would claim a delivery that did not
    happen."""
    run = make_run(
        agentRuntime=ENGINE, message="hello", sessionId="sess-1", userId="not-the-owner"
    )
    send = AsyncMock(return_value=None)

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=ADK_ENGINE)),
        patch.object(module, "send_message", send),
        # What the engine answers for a session read under any other user.
        patch.object(module, "read_session", AsyncMock(return_value={})),
        patch.object(module.cloud_platform_token, "get", AsyncMock(return_value="tok")),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.SessionNotFoundError) as error:
            await module.SendAgentMessageExecutor().execute(run)

    assert "not-the-owner" in str(error.value)
    assert error.value.status_label == "No such session"
    send.assert_not_awaited()
    port_client.report_run_completed.assert_not_awaited()


async def test_the_pair_is_not_proved_where_the_engine_cannot_be_asked(
    module: Any, port_client: MagicMock
) -> None:
    """An engine publishing no session read leaves the pair unprovable, and refusing every session
    on it would be worse than sending."""
    run = make_run(
        agentRuntime=ENGINE, message="hello", sessionId="sess-1", userId="someone"
    )
    read_session = AsyncMock(return_value={})
    send = AsyncMock(return_value=None)

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=STREAM_ONLY_ENGINE)),
        patch.object(module, "send_message", send),
        patch.object(module, "read_session", read_session),
        patch.object(module.cloud_platform_token, "get", AsyncMock(return_value="tok")),
    ):
        mock_ocean.port_client = port_client
        await module.SendAgentMessageExecutor().execute(run)

    read_session.assert_not_awaited()
    send.assert_awaited_once()


async def test_a_user_is_refused_on_a2a_rather_than_dropped(
    module: Any, port_client: MagicMock
) -> None:
    """An A2A send carries the message alone, so a userId set on one would have no effect at all
    and the run would report a success that ignored it."""
    run = make_run(agentRuntime=ENGINE, message="hello", userId="someone")
    send = AsyncMock(return_value=None)

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=A2A_ENGINE)),
        patch.object(module, "send_message", send),
        patch.object(module.cloud_platform_token, "get", AsyncMock(return_value="tok")),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.SessionNotSupportedError) as error:
            await module.SendAgentMessageExecutor().execute(run)

    assert "userId" in str(error.value)
    send.assert_not_awaited()


async def test_a_tool_call_is_not_the_agents_answer(
    module: Any, port_client: MagicMock
) -> None:
    """A tool call and its response are stored as agent-authored events of their own, before the
    answer. Settling on one reports a turn still in flight and then drops its session.
    """
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    reads, _, _, dropped = await run_with_turn(
        module,
        port_client,
        run,
        ADK_ENGINE,
        [
            [tool_event("my-agent", call="lookup_order")],
            [tool_event("my-agent", response="lookup_order")],
            [event("my-agent", "order 7 shipped yesterday", complete=True)],
        ],
    )

    assert (
        "order 7 shipped yesterday"
        in port_client.report_run_completed.await_args.kwargs["message"]
    )
    dropped.assert_awaited_once()


async def test_the_session_read_precedes_the_send_on_a_session_the_run_opens(
    module: Any, port_client: MagicMock
) -> None:
    """The events collection answers to a permission of its own, so a credential that can query
    the engine but not read its sessions must not invoke the agent first."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)
    send = AsyncMock(return_value=None)

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=ADK_ENGINE)),
        patch.object(module, "send_message", send),
        patch.object(module, "create_session", AsyncMock(return_value="session-1")),
        patch.object(module, "delete_session", AsyncMock()),
        patch.object(
            module,
            "read_session_events",
            AsyncMock(side_effect=http_error({"error": {"message": "denied"}}, 403)),
        ),
        patch.object(module.cloud_platform_token, "get", AsyncMock(return_value="tok")),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.SendAgentMessageError):
            await module.SendAgentMessageExecutor().execute(run)

    send.assert_not_awaited()


async def test_the_agent_thinking_aloud_is_not_its_answer(
    module: Any, port_client: MagicMock
) -> None:
    """A turn is a stream of its own: text before a tool call, the call, its response, then the
    answer. Only turnComplete says the model's response is finished."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    reads, _, _, dropped = await run_with_turn(
        module,
        port_client,
        run,
        ADK_ENGINE,
        [
            [event("my-agent", "Let me look that up")],
            [tool_event("my-agent", call="lookup_order")],
            [event("my-agent", "order 7 shipped yesterday", complete=True)],
        ],
    )

    completed = port_client.report_run_completed.await_args.kwargs
    assert "order 7 shipped yesterday" in completed["message"]
    assert "Let me look that up" not in completed["message"]
    dropped.assert_awaited_once()


async def test_a_send_cut_off_mid_stream_is_read_from_the_session_instead(
    module: Any, port_client: MagicMock
) -> None:
    """The streaming send holds the connection while the agent works, so a turn outlasting it must
    not lose the outcome the session is about to record."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)

    reads, _, _, dropped = await run_with_turn(
        module,
        port_client,
        run,
        ADK_ENGINE,
        [[event("my-agent", "the answer", complete=True)]],
        send=httpx.ReadTimeout("the agent is still working"),
    )

    assert port_client.report_run_completed.await_args.kwargs["success"] is True
    dropped.assert_awaited_once()


async def test_a_send_cut_off_with_nowhere_to_read_from_is_unknown(
    module: Any, port_client: MagicMock
) -> None:
    """Without a session there is nothing to fall back to, so the outcome stays unknown."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.SendAgentMessageIndeterminateError):
        await run_executor(
            module, port_client, run, A2A_ENGINE, send=httpx.ReadTimeout("cut off")
        )


async def test_a_streaming_body_that_is_not_an_object_carries_no_task(
    module: Any, port_client: MagicMock
) -> None:
    """`:streamQuery` answers with GoogleApiHttpBody, so a success body need not be an object and
    must not be indexed as one after the agent was already invoked."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    await run_executor(
        module, port_client, run, ADK_ENGINE, send_body=[{"chunk": "one"}]
    )

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert completed["message"] == f"Message sent to {ENGINE} via stream_query"


async def test_an_opened_session_is_dropped_when_the_read_before_the_send_fails(
    module: Any, port_client: MagicMock
) -> None:
    """The read proving the events permission runs after the session is opened, so its failure must
    not leave the session behind."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)
    drop_session = AsyncMock()

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=ADK_ENGINE)),
        patch.object(module, "send_message", AsyncMock(return_value=None)),
        patch.object(module, "create_session", AsyncMock(return_value="session-1")),
        patch.object(module, "delete_session", drop_session),
        patch.object(
            module,
            "read_session_events",
            AsyncMock(side_effect=http_error({"error": {"message": "denied"}}, 403)),
        ),
        patch.object(module.cloud_platform_token, "get", AsyncMock(return_value="tok")),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.SendAgentMessageError):
            await module.SendAgentMessageExecutor().execute(run)

    drop_session.assert_awaited_once()
