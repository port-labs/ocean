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


async def test_waiting_is_refused_on_a_streaming_agent_before_the_send(
    module: Any, port_client: MagicMock
) -> None:
    """A streaming send answers with nothing, and the conversation it records carries no marker
    this can rely on to tell a finished answer from an agent still working. Refused before the
    message goes out rather than waited out and timed out."""
    run = make_run(agentRuntime=ENGINE, message="hello", waitForCompletion=True)
    send = AsyncMock(return_value=None)

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=ADK_ENGINE)),
        patch.object(module, "send_message", send),
        patch.object(module.cloud_platform_token, "get", AsyncMock(return_value="tok")),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.WaitNotSupportedError) as error:
            await module.SendAgentMessageExecutor().execute(run)

    assert "A2A" in str(error.value)
    assert error.value.status_label == "Wait unsupported"
    send.assert_not_awaited()
    port_client.report_run_completed.assert_not_awaited()


async def test_a_streaming_send_still_carries_a_session_it_is_given(
    module: Any, port_client: MagicMock
) -> None:
    """Continuing a conversation does not depend on waiting for it."""
    run = make_run(
        agentRuntime=ENGINE, message="hello", sessionId="sess-1", userId="someone"
    )

    send = await run_executor(module, port_client, run, ADK_ENGINE)

    _, _, payload, *_ = send.await_args.args
    assert payload["input"]["session_id"] == "sess-1"
    assert port_client.report_run_completed.await_args.kwargs["success"] is True


async def test_an_engine_shape_this_cannot_read_is_reported_not_raised_raw(
    module: Any, port_client: MagicMock
) -> None:
    """The transport is chosen from the engine's own payload, so a method without the field it is
    chosen from must report a reason rather than a key error in front of a customer."""
    run = make_run(agentRuntime=ENGINE, message="hello")
    engine = {"spec": {"classMethods": [{"api_mode": "stream"}]}}

    with pytest.raises(module.SendAgentMessageError) as error:
        await run_executor(module, port_client, run, engine)

    assert "cannot read" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


async def test_a_method_without_an_api_mode_is_refused_by_name(
    module: Any, port_client: MagicMock
) -> None:
    """Absent reads as the unary mode, which carries no message, so the engine is refused for what
    it publishes rather than for a missing key."""
    run = make_run(agentRuntime=ENGINE, message="hello")
    engine = {"spec": {"classMethods": [{"name": "do_something"}]}}

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, engine)

    assert "do_something" in str(error.value)


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.ReadTimeout("no bytes yet"), id="read timeout"),
        pytest.param(httpx.ReadError("connection dropped"), id="read error"),
    ],
)
async def test_a_response_that_was_not_read_still_reports_the_send(
    module: Any, port_client: MagicMock, failure: Exception
) -> None:
    """The request was written in full and the invocation is the request, so the agent has the
    message: telling the caller to check whether to resend would invite a second invocation.
    """
    run = make_run(agentRuntime=ENGINE, message="hello")

    await run_executor(module, port_client, run, ADK_ENGINE, send=failure)

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert completed["message"] == f"Message sent to {ENGINE} via stream_query"


async def test_a_request_lost_before_it_was_written_is_still_unknown(
    module: Any, port_client: MagicMock
) -> None:
    """A write that did not finish leaves it open whether the agent was invoked at all."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.SendAgentMessageIndeterminateError) as error:
        await run_executor(
            module, port_client, run, ADK_ENGINE, send=httpx.WriteTimeout("stalled")
        )

    assert error.value.status_label == "Outcome unknown"
    port_client.report_run_completed.assert_not_awaited()
