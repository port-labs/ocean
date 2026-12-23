import json
from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import port_ocean.context.ocean as ocean_module
import pytest
from port_ocean.context.ocean import PortOceanContext, initialize_port_ocean_context
from port_ocean.core.models import (
    ActionRun,
    IntegrationActionInvocationPayload,
    RunStatus,
    WorkflowIntegrationActionConfig,
    WorkflowNodeRun,
    WorkflowNodeRunStatus,
)
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

from gcp_core.actions.exceptions import AccessTokenError, MissingAccessTokenError

ACTION = "send_agent_message"
ENGINE = "projects/308151239094/locations/us-east1/reasoningEngines/4908008800159531008"


def method(name: str, api_mode: str, *properties: str) -> dict[str, Any]:
    """A class method as an engine publishes it. `parameters` carries the schema that says
    whether a message can be sent through it."""
    return {
        "name": name,
        "api_mode": api_mode,
        "parameters": {"properties": {p: {"type": "string"} for p in properties}},
    }


# Read from the engine ENGINE names, which is live: a GET on it reproduces this exactly.
# `stream_query` is published before `stream_query`, so it is the one chosen by order.
ADK_ENGINE = {
    "spec": {
        "agentFramework": "google-adk",
        "classMethods": [
            method("get_session", "", "session_id", "user_id"),
            method("list_sessions", "", "user_id"),
            method("create_session", "", "session_id", "state", "user_id"),
            method("delete_session", "", "session_id", "user_id"),
            method("register_feedback", "", "feedback"),
            method("async_get_session", "async", "session_id", "user_id"),
            method("async_search_memory", "async", "query", "user_id"),
            method(
                "stream_query",
                "stream",
                "message",
                "run_config",
                "session_id",
                "user_id",
            ),
            method(
                "async_stream_query",
                "async_stream",
                "message",
                "run_config",
                "session_events",
                "session_id",
                "user_id",
            ),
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
# Publishes, but nothing that carries a message.
NO_MESSAGE_ENGINE = {
    "spec": {"classMethods": [method("register_feedback", "", "feedback")]}
}
# Not one of the three: what a framework publishing only the unary method looks like.
# Publishes no get_session, which is the point: the session read no longer needs one.
UNARY_ENGINE = {
    "spec": {"classMethods": [method("query", "", "message", "user_id", "session_id")]}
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
    """gcp_core modules read ocean.integration_config at import time, so the import follows the
    context fixture."""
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


def http_error(body: Any, status_code: int = 404) -> httpx.HTTPStatusError:
    response = httpx.Response(
        status_code, json=body, request=httpx.Request("GET", "https://x")
    )
    return httpx.HTTPStatusError("boom", request=response.request, response=response)


async def run_executor(
    module: Any,
    port_client: MagicMock,
    run: Any,
    engine: Any,
    send: Any = None,
    send_body: Any = {},
    session: Any = None,
    create: Any = None,
    conversation: Any = None,
) -> MagicMock:
    read = (
        AsyncMock(side_effect=engine)
        if isinstance(engine, Exception)
        else AsyncMock(return_value=engine)
    )
    send_mock = (
        AsyncMock(side_effect=send) if send else AsyncMock(return_value=send_body)
    )
    create_mock = create or AsyncMock(
        return_value={
            "name": f"{ENGINE}/sessions/1435616355108782080",
            "userId": "jason",
            "createTime": "2026-12-22T14:26:59.735625Z",
            "updateTime": "2026-12-22T14:26:59.735625Z",
        }
    )
    session_mock = (
        AsyncMock(side_effect=session)
        if isinstance(session, Exception)
        else AsyncMock(
            return_value=session if session is not None else {"userId": "jason"}
        )
    )
    events_mock = (
        AsyncMock(side_effect=conversation)
        if isinstance(conversation, Exception)
        else AsyncMock(
            return_value=conversation if conversation is not None else ([], True)
        )
    )
    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", read),
        patch.object(module, "send_message", send_mock),
        patch("gcp_core.actions.sessions.create_session", create_mock),
        patch("gcp_core.actions.sessions.read_session_events", events_mock),
        patch.object(module, "read_session", session_mock),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        await module.SendAgentMessageExecutor().execute(run)
    return send_mock


async def test_an_agent_that_streams_is_reached_through_stream_query(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello")

    send = await run_executor(module, port_client, run, ADK_ENGINE)

    name, endpoint, payload, token, _ = send.await_args.args
    assert name == ENGINE
    assert endpoint == ":streamQuery"
    # The engine publishes stream_query first and both are served by :streamQuery, so the
    # engine's own ordering decides rather than a list of framework names kept here.
    assert payload == {
        "classMethod": "stream_query",
        "input": {"message": "hello", "user_id": "run-123"},
    }
    assert token == "tok"


async def test_an_agent_that_speaks_a2a_is_reached_through_message_send(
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
    # The wire takes `content` and the enum spelling of `role`; a body using the schema's
    # own spelling reaches the agent and fails inside it.
    assert payload["message"]["role"] == "ROLE_USER"
    assert payload["message"]["content"] == [{"text": "hello"}]
    assert payload["message"]["messageId"]
    assert port_client.report_run_completed.await_args.kwargs["message"].endswith(
        "task task-1 (TASK_STATE_SUBMITTED)"
    )


async def test_an_agent_publishing_only_the_unary_method_is_reached_through_query(
    module: Any, port_client: MagicMock
) -> None:
    """A framework that publishes `query` and nothing streamed is still a messageable agent."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    send = await run_executor(
        module, port_client, run, UNARY_ENGINE, send_body={"output": "the answer"}
    )

    _, endpoint, payload, *_ = send.await_args.args
    assert endpoint == ":query"
    assert payload["classMethod"] == "query"
    completed = port_client.report_run_completed.await_args.kwargs
    assert "the answer" in completed["message"]
    assert completed["status_label"] == "Agent answered"


async def test_the_transport_is_pinned_to_the_api_mode_values(module: Any) -> None:
    """Routing turns on these exact values; a rename would send every A2A agent down another
    path without failing a test."""
    assert module.A2A_API_MODE == "a2a_extension"
    assert module.STREAMING_API_MODES == frozenset({"stream", "async_stream"})


async def test_an_agent_publishing_nothing_is_refused_by_name(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, SILENT_ENGINE)

    # The API lists an engine's methods when it refuses one, so a spec without the field is not
    # evidence that the engine publishes none.
    assert "does not carry classMethods" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


async def test_a_class_method_that_takes_no_message_is_refused(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        agentRuntime=ENGINE,
        message="hello",
        classMethod="streaming_agent_run_with_events",
    )

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, ADK_ENGINE)

    assert "takes no message" in str(error.value)


async def test_a_class_method_naming_an_a2a_method_is_refused(
    module: Any, port_client: MagicMock
) -> None:
    """One endpoint serves every A2A method, so the name would be accepted and then play no part."""
    run = make_run(agentRuntime=ENGINE, message="hello", classMethod="on_message_send")
    send = AsyncMock(return_value=None)

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=A2A_ENGINE)),
        patch.object(module, "send_message", send),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.AgentNotTriggerableError):
            await module.SendAgentMessageExecutor().execute(run)

    send.assert_not_awaited()


@pytest.mark.parametrize("field", ["sessionId", "userId"])
async def test_a_session_input_is_refused_on_a2a_rather_than_dropped(
    module: Any, port_client: MagicMock, field: str
) -> None:
    """Neither reaches an A2A send, and a run that disregards what it was asked for is worse
    than one that stops."""
    extra = {field: "x"} if field == "userId" else {field: "x", "userId": "someone"}
    run = make_run(agentRuntime=ENGINE, message="hello", **extra)

    with pytest.raises(module.SessionNotSupportedError) as error:
        await run_executor(module, port_client, run, A2A_ENGINE)

    assert field in str(error.value)


async def test_a_session_the_user_cannot_address_is_refused_before_the_send(
    module: Any, port_client: MagicMock
) -> None:
    """A send naming another user's session answers 200 and the turn lands in no session either
    can read, so the run would claim a delivery that did not happen."""
    run = make_run(
        agentRuntime=ENGINE, message="hello", sessionId="sess-1", userId="not-the-owner"
    )
    send = AsyncMock(return_value=None)

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=ADK_ENGINE)),
        patch.object(module, "send_message", send),
        patch.object(
            module, "read_session", AsyncMock(return_value={"userId": "someone-else"})
        ),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.SessionNotFoundError) as error:
            await module.SendAgentMessageExecutor().execute(run)

    assert "not-the-owner" in str(error.value)
    send.assert_not_awaited()


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(
            {
                "code": 498,
                "message": "'float' object has no attribute 'split'",
                "errorCode": "498",
                "errorMessage": "'float' object has no attribute 'split'",
            },
            id="flat, as streamQuery returns it",
        ),
        pytest.param({"error": {"code": 404, "message": "nope"}}, id="wrapped"),
    ],
)
async def test_an_error_inside_a_successful_send_is_not_a_delivery(
    module: Any, port_client: MagicMock, body: Any
) -> None:
    """raise_for_status never fires on a 2xx, so the body decides whether the agent took it. The
    flat body is measured: an agent that raises inside its own method answers :streamQuery with
    HTTP 200 and this body, where a request the API itself refuses answers 400."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.AgentRuntimeError):
        await run_executor(module, port_client, run, ADK_ENGINE, send_body=body)

    port_client.report_run_completed.assert_not_awaited()


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.ConnectError("no route"), id="connect"),
        pytest.param(httpx.ConnectTimeout("no answer"), id="connect timeout"),
        pytest.param(httpx.PoolTimeout("no connection"), id="pool"),
    ],
)
async def test_a_send_that_never_left_is_a_failure_not_an_unknown_outcome(
    module: Any, port_client: MagicMock, failure: Exception
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(module, port_client, run, ADK_ENGINE, send=failure)

    assert not isinstance(error.value, module.SendAgentMessageIndeterminateError)


async def test_a_read_that_was_cut_off_does_not_claim_the_message_arrived(
    module: Any, port_client: MagicMock
) -> None:
    """A reset partway through the response proves the request was written, not that the agent
    acted on it, so it is reported the same way as every other cut-off send."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.SendAgentMessageIndeterminateError):
        await run_executor(
            module, port_client, run, ADK_ENGINE, send=httpx.ReadError("dropped")
        )


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.WriteTimeout("stalled"), id="lost before it was written"),
        # The whole-turn bound wraps connect, the pool wait and the write as well as the read, and
        # `timeoutSeconds` can be shorter than the connect bound, so it cannot claim delivery.
        pytest.param(TimeoutError("outlasted its bound"), id="the turn bound"),
    ],
)
async def test_a_send_whose_outcome_cannot_be_established_says_so(
    module: Any, port_client: MagicMock, failure: Exception
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.SendAgentMessageIndeterminateError) as error:
        await run_executor(module, port_client, run, ADK_ENGINE, send=failure)

    assert error.value.status_label == "Outcome unknown"
    port_client.report_run_completed.assert_not_awaited()


async def test_an_empty_stream_query_body_is_not_reported_as_a_delivered_message(
    module: Any, port_client: MagicMock
) -> None:
    """A stock ADK engine publishes stream_query before async_stream_query, so this is the method
    the action picks. An agent whose own model refuses answers 200 with no bytes at all, where the
    async method answers the same failure with a readable error body."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.SendAgentMessageIndeterminateError) as error:
        await run_executor(module, port_client, run, ADK_ENGINE, send_body=None)

    assert "no bytes at all" in str(error.value)
    assert error.value.status_label == "Outcome unknown"
    port_client.report_run_completed.assert_not_awaited()


async def test_a_body_that_does_not_parse_is_still_a_delivered_message(
    module: Any, port_client: MagicMock
) -> None:
    """GoogleApiHttpBody need not be JSON, so text the agent did return is a send rather than the
    silence a failed turn answers with."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    await run_executor(
        module, port_client, run, ADK_ENGINE, send_body="chunk one\nchunk two"
    )

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert completed["status_label"] == "Message sent"


async def test_a_body_with_no_documented_answer_reports_the_send(
    module: Any, port_client: MagicMock
) -> None:
    """A streaming body is an arbitrary payload whose contents are documented nowhere, so it is
    not claimed as an answer."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    await run_executor(
        module, port_client, run, ADK_ENGINE, send_body=[{"chunk": "one"}]
    )

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["message"] == f"Message sent to {ENGINE} via stream_query"
    assert completed["status_label"] == "Message sent"


async def test_the_ids_are_published_for_a_later_step(
    module: Any, port_client: MagicMock
) -> None:
    """A later node reads the task back or continues the conversation, which it cannot do from
    prose in a log. Only a workflow node carries output, which is the kind this action runs as.
    """
    run = WorkflowNodeRun(
        id="wf-1",
        node_uid="node-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="gcp",
            integrationInvocationType=ACTION,
            integrationActionExecutionProperties={
                "agentRuntime": ENGINE,
                "message": "hello",
            },
        ),
    )

    await run_executor(
        module,
        port_client,
        run,
        A2A_ENGINE,
        send_body={"task": {"id": "task-1", "contextId": "ctx-1"}},
    )

    assert run.output == {
        "agentRuntime": ENGINE,
        "transport": "A2A",
        "taskId": "task-1",
        "contextId": "ctx-1",
    }


async def test_an_action_run_has_no_output_to_publish_to(
    module: Any, port_client: MagicMock
) -> None:
    """A self-service run carries no output field at all, so writing one would raise."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    await run_executor(
        module, port_client, run, A2A_ENGINE, send_body={"task": {"id": "task-1"}}
    )

    assert port_client.report_run_completed.await_args.kwargs["success"] is True


@pytest.mark.parametrize(
    "properties",
    [
        pytest.param({"message": "hello"}, id="no agentRuntime"),
        pytest.param({"agentRuntime": ENGINE}, id="no message"),
        pytest.param({"agentRuntime": ENGINE, "message": ""}, id="empty message"),
        pytest.param(
            {"agentRuntime": "not-a-name", "message": "x"}, id="not a resource name"
        ),
        pytest.param(
            {"agentRuntime": ENGINE, "message": "x", "sessionId": "s"},
            id="a session with no user",
        ),
        pytest.param(
            {"agentRuntime": ENGINE, "message": "x", "timeoutSeconds": 0},
            id="a timeout below one second",
        ),
        pytest.param(
            {"agentRuntime": ENGINE, "message": "x", "timeoutSeconds": 999999},
            id="a timeout past the ceiling",
        ),
        # An expression that resolved to nothing must not read as "no context".
        pytest.param(
            {"agentRuntime": ENGINE, "message": "x", "contextId": ""},
            id="an empty context",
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
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(InvalidActionParametersError):
            await module.SendAgentMessageExecutor().execute(run)

    read.assert_not_awaited()


async def test_the_timeout_input_overrides_the_action_s_own_bound(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello", timeoutSeconds=42)

    send = await run_executor(module, port_client, run, ADK_ENGINE)

    assert send.await_args.args[4] == 42.0


async def test_runs_on_one_session_are_queued_together(module: Any) -> None:
    executor = module.SendAgentMessageExecutor()

    assert (
        await executor._get_partition_key(
            make_run(agentRuntime=ENGINE, message="x", sessionId="s", userId="u")
        )
        == "s"
    )
    assert (
        await executor._get_partition_key(make_run(agentRuntime=ENGINE, message="x"))
        is None
    )


async def test_an_engine_shape_this_cannot_read_is_reported_not_raised_raw(
    module: Any, port_client: MagicMock
) -> None:
    """The transport is chosen from the engine's payload, so a method without the field it is
    chosen from must report a reason rather than a key error in front of a customer."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(
            module,
            port_client,
            run,
            {"spec": {"classMethods": [{"api_mode": "stream"}]}},
        )

    assert "cannot read" in str(error.value)


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.ConnectError("no route"), id="unreachable"),
        pytest.param(http_error({"error": {"message": "denied"}}, 403), id="refused"),
    ],
)
async def test_a_failed_engine_read_is_reported_not_raised_raw(
    module: Any, port_client: MagicMock, failure: Exception
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.AgentRuntimeError):
        await run_executor(module, port_client, run, failure)


async def test_a_credential_failure_is_typed_not_raised_raw(
    module: Any, port_client: MagicMock
) -> None:
    """The first credential of every run is read before anything else, and neither half of a
    credential failure descends from the other."""
    from google.auth import exceptions as auth_exceptions

    run = make_run(agentRuntime=ENGINE, message="hello")
    read = AsyncMock()

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", read),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(side_effect=auth_exceptions.RefreshError("503")),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(AccessTokenError):
            await module.SendAgentMessageExecutor().execute(run)

    read.assert_not_awaited()


async def test_a_credential_yielding_no_token_is_typed(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello")

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock()),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value=None),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(MissingAccessTokenError):
            await module.SendAgentMessageExecutor().execute(run)


async def test_an_answer_does_not_cost_the_run_its_session(
    module: Any, port_client: MagicMock
) -> None:
    """The caller still needs to know which conversation the turn landed in, so reporting the
    agent's words must not replace the context around them."""
    run = make_run(
        agentRuntime=ENGINE, message="hello", sessionId="sess-1", userId="jason"
    )

    await run_executor(
        module, port_client, run, UNARY_ENGINE, send_body={"output": "the answer"}
    )

    message = port_client.report_run_completed.await_args.kwargs["message"]
    assert "session sess-1" in message
    assert "the answer" in message


@pytest.mark.parametrize("value", [42, 42.0])
async def test_a_numeric_input_takes_what_port_sends_it(
    module: Any, port_client: MagicMock, value: Any
) -> None:
    """Port types a numeric input as `number`, which carries 42.0 as readily as 42."""
    run = make_run(agentRuntime=ENGINE, message="hello", timeoutSeconds=value)

    send = await run_executor(module, port_client, run, ADK_ENGINE)

    assert send.await_args.args[4] == 42.0


async def test_the_pair_is_proved_whatever_the_engine_publishes(
    module: Any, port_client: MagicMock
) -> None:
    """The read addresses the session directly, so it no longer depends on the engine publishing
    a method to ask with."""
    checked = AsyncMock(return_value={"userId": "jason"})
    run = make_run(
        agentRuntime=ENGINE,
        message="hello",
        sessionId="s-1",
        userId="jason",
    )

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=UNARY_ENGINE)),
        patch.object(module, "send_message", AsyncMock(return_value={"output": "hi"})),
        patch.object(module, "read_session", checked),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        await module.SendAgentMessageExecutor().execute(run)

    assert checked.await_args is not None
    assert checked.await_args.args[1] == "s-1"
    assert port_client.report_run_completed.await_args.kwargs["success"] is True


async def test_the_user_the_message_was_sent_as_is_published(
    module: Any, port_client: MagicMock
) -> None:
    """A session is addressed by user and session together, so a step that closes the conversation
    needs both, and the default is the run id, which nothing else reveals."""
    run = WorkflowNodeRun(
        id="wf-run-1",
        node_uid="node-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="gcp",
            integrationInvocationType=ACTION,
            integrationActionExecutionProperties={
                "agentRuntime": ENGINE,
                "message": "hello",
            },
        ),
    )

    await run_executor(
        module, port_client, run, UNARY_ENGINE, send_body={"output": "hi"}
    )

    assert run.output["userId"] == "wf-run-1"


async def test_an_a2a_send_publishes_no_user_because_it_addresses_none(
    module: Any, port_client: MagicMock
) -> None:
    """A2A threads by task context, so there is no user to publish, and reading one out of the
    branch that never set it would fail the run outright."""
    run = WorkflowNodeRun(
        id="wf-run-2",
        node_uid="node-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="gcp",
            integrationInvocationType=ACTION,
            integrationActionExecutionProperties={
                "agentRuntime": ENGINE,
                "message": "hello",
            },
        ),
    )

    await run_executor(
        module, port_client, run, A2A_ENGINE, send_body={"task": {"id": "t-1"}}
    )

    assert "userId" not in run.output
    assert run.output["taskId"] == "t-1"


async def test_a_context_reaches_the_agent_inside_the_message(
    module: Any, port_client: MagicMock
) -> None:
    """The API takes it on the message. At the body root it answers 400."""
    run = make_run(agentRuntime=ENGINE, message="hello", contextId="ctx-1")

    send = await run_executor(
        module, port_client, run, A2A_ENGINE, send_body={"task": {"id": "t-1"}}
    )

    assert send.await_args is not None
    assert send.await_args.args[2] == {
        "message": {
            "role": "ROLE_USER",
            "messageId": send.await_args.args[2]["message"]["messageId"],
            "content": [{"text": "hello"}],
            "contextId": "ctx-1",
        }
    }


async def test_no_context_sends_no_context_key(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello")

    send = await run_executor(
        module, port_client, run, A2A_ENGINE, send_body={"task": {"id": "t-1"}}
    )

    assert send.await_args is not None
    assert "contextId" not in send.await_args.args[2]["message"]


async def test_a_context_is_refused_where_it_cannot_act(
    module: Any, port_client: MagicMock
) -> None:
    """Only A2A threads by task context. On the other transports the input would be dropped, which
    is what sessionId and userId are refused on A2A to avoid."""
    run = make_run(agentRuntime=ENGINE, message="hello", contextId="ctx-1")
    send = AsyncMock()

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=UNARY_ENGINE)),
        patch.object(module, "send_message", send),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.SessionNotSupportedError):
            await module.SendAgentMessageExecutor().execute(run)

    send.assert_not_awaited()


async def test_the_context_sent_is_published_when_no_task_comes_back(
    module: Any, port_client: MagicMock
) -> None:
    """A supplied context is known without asking the response, so the next node can continue the
    conversation whatever the agent answered with."""
    run = WorkflowNodeRun(
        id="wf-ctx",
        node_uid="node-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="gcp",
            integrationInvocationType=ACTION,
            integrationActionExecutionProperties={
                "agentRuntime": ENGINE,
                "message": "hello",
                "contextId": "ctx-1",
            },
        ),
    )

    await run_executor(module, port_client, run, A2A_ENGINE, send_body={})

    assert run.output["contextId"] == "ctx-1"


async def test_the_agent_s_own_context_wins_over_the_one_sent(
    module: Any, port_client: MagicMock
) -> None:
    run = WorkflowNodeRun(
        id="wf-ctx2",
        node_uid="node-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="gcp",
            integrationInvocationType=ACTION,
            integrationActionExecutionProperties={
                "agentRuntime": ENGINE,
                "message": "hello",
                "contextId": "ctx-1",
            },
        ),
    )

    await run_executor(
        module,
        port_client,
        run,
        A2A_ENGINE,
        send_body={"task": {"id": "t-1", "contextId": "ctx-from-agent"}},
    )

    assert run.output["contextId"] == "ctx-from-agent"


@pytest.mark.parametrize(
    "properties,expected",
    [
        pytest.param({"sessionId": "s-1"}, "s-1", id="a session"),
        pytest.param({"contextId": "ctx-1"}, "ctx-1", id="a context"),
        pytest.param({}, None, id="neither"),
        pytest.param({"contextId": 7}, None, id="a context that is not a string"),
    ],
)
async def test_runs_in_one_conversation_are_queued_behind_each_other(
    module: Any, properties: dict[str, Any], expected: str | None
) -> None:
    """A session on the other transports, a task context on A2A: both name one conversation, and
    turns within one are ordered."""
    run = make_run(agentRuntime=ENGINE, message="hello", **properties)

    key = await module.SendAgentMessageExecutor()._get_partition_key(run)

    assert key == expected


async def test_the_refusal_names_no_route_the_override_also_refuses(
    module: Any, port_client: MagicMock
) -> None:
    """`accepts_a_message` requires a parameter called `message` on both the automatic and the
    `classMethod` path, so advising a method that takes one under another name named a route that
    does not exist. The restriction itself stays, and lives in the input's description.
    """
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, NO_MESSAGE_ENGINE)

    assert "another name" not in str(error.value)
    assert "message parameter" in str(error.value)
    assert "register_feedback" in str(error.value)


async def test_an_a2a_success_body_carries_a_task_and_no_flat_error(
    module: Any, port_client: MagicMock
) -> None:
    """Why `error_message` on a 2xx is inert here: A2A answers success under `task` and failure as
    a 4xx. The check earns its place on `:streamQuery`, whose body is documented nowhere.
    """
    run = make_run(agentRuntime=ENGINE, message="hello")
    body = {
        "task": {
            "id": "t-1",
            "contextId": "ctx-1",
            "status": {"state": "TASK_STATE_WORKING"},
        }
    }

    assert module.error_message(body) is None

    await run_executor(module, port_client, run, A2A_ENGINE, send_body=body)

    assert port_client.report_run_completed.await_args.kwargs["success"] is True


@pytest.mark.parametrize(
    "properties",
    [
        pytest.param({"sessionId": ""}, id="an empty session"),
        pytest.param({"userId": ""}, id="an empty user"),
        pytest.param({"classMethod": ""}, id="an empty class method"),
    ],
)
async def test_an_expression_that_resolved_to_nothing_is_refused(
    module: Any, port_client: MagicMock, properties: dict[str, Any]
) -> None:
    """An empty value would read as absent, and the send would quietly do something other than what
    it was asked: open a new session, send as the run id, or pick the method itself."""
    run = make_run(agentRuntime=ENGINE, message="hello", **properties)
    send = AsyncMock()

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=ADK_ENGINE)),
        patch.object(module, "send_message", send),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(InvalidActionParametersError):
            await module.SendAgentMessageExecutor().execute(run)

    send.assert_not_awaited()


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.WriteTimeout("stalled mid-write"), id="write timed out"),
        pytest.param(httpx.WriteError("broke mid-write"), id="write failed"),
        pytest.param(httpx.RemoteProtocolError("server hung up"), id="server hung up"),
    ],
)
async def test_a_send_that_may_have_left_is_never_a_definite_failure(
    module: Any, port_client: MagicMock, failure: Exception
) -> None:
    """httpx has twelve transport failures and only six of them prove the request never left."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.SendAgentMessageIndeterminateError):
        await run_executor(module, port_client, run, ADK_ENGINE, send=failure)


async def test_a_named_method_is_sent_even_when_the_spec_lists_none(
    module: Any, port_client: MagicMock
) -> None:
    """A source-deployed engine answers `:query` while carrying no classMethods, so refusing a
    method the caller named would refuse an agent that works. The API resolves the name itself.
    """
    run = make_run(
        agentRuntime=ENGINE, message="hello", classMethod="query", userId="jason"
    )

    send = await run_executor(
        module, port_client, run, SILENT_ENGINE, send_body={"output": "hi"}
    )

    assert send.await_args is not None
    assert send.await_args.args[1] == module.QUERY_ENDPOINT
    assert send.await_args.args[2] == {
        "classMethod": "query",
        "input": {"message": "hello", "user_id": "jason"},
    }
    assert port_client.report_run_completed.await_args.kwargs["success"] is True


async def test_nothing_to_choose_from_is_still_refused(
    module: Any, port_client: MagicMock
) -> None:
    """Without a named method there is no list to pick from, so the send cannot guess a transport."""
    run = make_run(agentRuntime=ENGINE, message="hello", userId="jason")

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, SILENT_ENGINE)

    assert "no method can be chosen" in str(error.value)
    assert "the names it does" in str(error.value)


async def test_api_mode_sends_a_named_method_to_the_streaming_endpoint(
    module: Any, port_client: MagicMock
) -> None:
    """Each endpoint serves only its own methods, so a streaming method sent to `:query` is
    reported as not existing. Nothing on a spec-less engine says which methods stream.
    """
    run = make_run(
        agentRuntime=ENGINE,
        message="hello",
        classMethod="stream_query",
        apiMode="stream",
        userId="jason",
    )

    send = await run_executor(module, port_client, run, SILENT_ENGINE)

    assert send.await_args is not None
    assert send.await_args.args[1] == module.STREAM_QUERY_ENDPOINT


async def test_an_engine_that_declares_its_modes_refuses_api_mode(
    module: Any, port_client: MagicMock
) -> None:
    """The published api_mode is the engine's own answer, so a second one would contradict it."""
    run = make_run(
        agentRuntime=ENGINE, message="hello", classMethod="query", apiMode="stream"
    )

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, ADK_ENGINE)

    assert "would contradict it" in str(error.value)


@pytest.mark.parametrize(
    "properties",
    [
        pytest.param(
            {"classMethod": "q", "apiMode": "nonsense"}, id="a mode nothing serves"
        ),
        pytest.param({"apiMode": "stream"}, id="a mode with no method to route"),
    ],
)
async def test_an_unusable_api_mode_fails_before_any_call(
    module: Any, port_client: MagicMock, properties: dict[str, Any]
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello", **properties)
    read = AsyncMock()

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", read),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(InvalidActionParametersError):
            await module.SendAgentMessageExecutor().execute(run)

    read.assert_not_awaited()


@pytest.mark.parametrize(
    "failure, expected_detail",
    [
        pytest.param(
            http_error(
                {
                    "error": {
                        "code": 404,
                        "message": "Session not found: sess-1",
                        "status": "NOT_FOUND",
                    }
                }
            ),
            "Session not found: sess-1",
            id="the API refuses the read and names the session",
        ),
        pytest.param(
            httpx.ConnectError("no route"),
            "no route",
            id="the read never reaches the API",
        ),
    ],
)
async def test_a_session_that_cannot_be_proved_stops_the_send(
    module: Any, port_client: MagicMock, failure: Exception, expected_detail: str
) -> None:
    """A send naming a session the user cannot address answers 200 and lands nowhere, so an
    unprovable session must stop before the message goes out rather than after."""
    run = make_run(
        agentRuntime=ENGINE, message="hello", sessionId="sess-1", userId="jason"
    )
    send = AsyncMock()

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock(return_value=ADK_ENGINE)),
        patch.object(module, "send_message", send),
        patch.object(module, "read_session", AsyncMock(side_effect=failure)),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.AgentRuntimeError) as error:
            await module.SendAgentMessageExecutor().execute(run)

    assert "sess-1" in str(error.value)
    assert expected_detail in str(error.value)
    send.assert_not_awaited()


async def test_a_named_method_the_engine_publishes_overrides_the_engine_ordering(
    module: Any, port_client: MagicMock
) -> None:
    """Three refusals are pinned above; this is the case classMethod exists for. The engine lists
    stream_query first, so naming stream_query proves the name is honoured rather than the
    ordering happening to agree."""
    run = make_run(agentRuntime=ENGINE, message="hello", classMethod="stream_query")

    send = await run_executor(module, port_client, run, ADK_ENGINE)

    _, endpoint, payload, *_ = send.await_args.args
    assert payload["classMethod"] == "stream_query"
    assert endpoint == module.STREAM_QUERY_ENDPOINT


async def test_naming_a_method_the_engine_lacks_is_answered_with_the_ones_it_has(
    module: Any, port_client: MagicMock
) -> None:
    """The input's own description promises this, and it is the likeliest way to get classMethod
    wrong."""
    run = make_run(agentRuntime=ENGINE, message="hello", classMethod="no_such_method")

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, ADK_ENGINE)

    assert "no method named 'no_such_method'" in str(error.value)
    assert "stream_query" in str(error.value)


async def test_an_engine_read_that_is_not_json_is_named_as_such(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello")
    failure = json.JSONDecodeError("not json", "doc", 0)

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(module, port_client, run, failure)

    assert "not JSON" in str(error.value)


async def test_a_refused_send_carries_the_api_s_own_message(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello")
    refusal = http_error(
        {"error": {"code": 429, "message": "Quota exceeded for requests"}},
        status_code=429,
    )

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(module, port_client, run, ADK_ENGINE, send=refusal)

    assert "Quota exceeded for requests" in str(error.value)


# Measured on a deployed engine: `only_message(message)` answers when sent `message` alone and
# fails execution when sent `user_id` as well.
BARE_ENGINE = {"spec": {"classMethods": [method("only_message", "", "message")]}}


async def test_a_method_declaring_only_a_message_is_sent_only_a_message(
    module: Any, port_client: MagicMock
) -> None:
    """Selection proves the method takes a message, not that it takes the user the run invents for
    it. The API answers a keyword a method does not declare by failing the execution."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    send = await run_executor(
        module, port_client, run, BARE_ENGINE, send_body={"output": "bare"}
    )

    _, _, payload, *_ = send.await_args.args
    assert payload["input"] == {"message": "hello"}


@pytest.mark.parametrize(
    "properties, refused",
    [
        pytest.param(
            {"sessionId": "s-1", "userId": "jason"}, "session_id", id="session"
        ),
        pytest.param({"userId": "jason"}, "user_id", id="user"),
    ],
)
async def test_an_input_the_method_cannot_take_is_refused_rather_than_dropped(
    module: Any,
    port_client: MagicMock,
    properties: dict[str, Any],
    refused: str,
) -> None:
    """Dropping it quietly would send the message somewhere the caller did not ask for, which is
    the mistake this pair was written to stop."""
    run = make_run(agentRuntime=ENGINE, message="hello", **properties)

    with pytest.raises(module.SessionNotSupportedError) as error:
        await run_executor(module, port_client, run, BARE_ENGINE)

    assert f"declares no '{refused}'" in str(error.value)


async def test_a_session_read_in_an_unreadable_shape_is_reported_not_raised(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        agentRuntime=ENGINE,
        message="hello",
        sessionId="s-1",
        userId="jason",
    )

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(
            module, port_client, run, ADK_ENGINE, session={"userId": ["not a user"]}
        )

    assert "cannot read" in str(error.value)


async def test_a_task_in_an_unreadable_shape_is_reported_not_raised(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(
            module,
            port_client,
            run,
            A2A_ENGINE,
            send_body={"task": {"id": "t1", "status": "done"}},
        )

    assert "cannot read" in str(error.value)


def test_a_schema_naming_its_parameters_only_in_required_is_read(module: Any) -> None:
    """Measured on the live A2A engine: `properties` is empty and the names sit in `required`."""
    published = module.PublishedMethod(
        name="on_message_send",
        api_mode="a2a_extension",
        parameters={"properties": {}, "required": ["message", "user_id"]},
    )

    assert published.declares("message") is True
    assert published.declares("user_id") is True
    assert published.declares("session_id") is False


async def test_a_method_whose_mode_this_action_cannot_reach_is_named(
    module: Any, port_client: MagicMock
) -> None:
    """`async` is published by live engines and no endpoint here serves it, so it must be refused
    rather than quietly sent to the unary endpoint."""
    engine = {"spec": {"classMethods": [method("async_query", "async", "message")]}}
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, engine)

    assert "async" in str(error.value)


async def test_the_modes_this_action_serves_are_named_without_an_empty_one(
    module: Any, port_client: MagicMock
) -> None:
    """The unary mode is the absence of a mode, so listing it leaves the sentence starting with a
    comma. This is the message a real engine produces."""
    engine = {"spec": {"classMethods": [method("async_query", "async", "message")]}}
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, engine)

    assert "one of a2a_extension" in str(error.value)
    assert "one of , " not in str(error.value)


async def test_a_method_that_publishes_no_parameters_is_not_refused_for_it(
    module: Any, port_client: MagicMock
) -> None:
    """Publishing no parameter list says nothing about what a method takes, and an engine that
    publishes no list at all is already sent to on the same reasoning. The API answers a keyword a
    method does not accept with a 400 naming it, so it has the last word either way."""
    engine = {"spec": {"classMethods": [{"name": "run", "api_mode": ""}]}}
    run = make_run(agentRuntime=ENGINE, message="hello")

    send = await run_executor(module, port_client, run, engine)

    assert send.await_args is not None
    _, _, payload, *_ = send.await_args.args
    assert payload["input"] == {"message": "hello"}
    assert port_client.report_run_completed.await_args.kwargs["success"] is True


async def test_a_user_the_method_never_took_is_not_published_for_a_later_step(
    module: Any, port_client: MagicMock
) -> None:
    """A step reading the user back would send it again, under a method that never took it, and
    the id would look like one the caller chose rather than one this action invented."""
    run = WorkflowNodeRun(
        id="wf-run-3",
        node_uid="node-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="gcp",
            integrationInvocationType=ACTION,
            integrationActionExecutionProperties={
                "agentRuntime": ENGINE,
                "message": "hello",
            },
        ),
    )
    engine = {"spec": {"classMethods": [{"name": "run", "api_mode": ""}]}}

    send = await run_executor(module, port_client, run, engine)

    assert send.await_args is not None
    _, _, payload, *_ = send.await_args.args
    assert "user_id" not in payload["input"]
    assert "userId" not in run.output


async def test_a_send_without_a_session_opens_one_under_the_user_named(
    module: Any, port_client: MagicMock
) -> None:
    """A conversation the caller did not open is still theirs to continue, so the send opens one
    and threads the message through it."""
    run = make_run(agentRuntime=ENGINE, message="hello", userId="jason")
    create = AsyncMock(return_value={"name": f"{ENGINE}/sessions/opened-1"})

    send = await run_executor(
        module,
        port_client,
        run,
        UNARY_ENGINE,
        send_body={"output": "hi"},
        create=create,
    )

    assert create.await_args is not None
    assert create.await_args.args[0] == ENGINE
    assert create.await_args.args[1] is None
    assert create.await_args.args[2] == {"userId": "jason"}
    assert send.await_args is not None
    assert send.await_args.args[2]["input"]["session_id"] == "opened-1"


async def test_an_opened_session_is_published_for_a_later_step(
    module: Any, port_client: MagicMock
) -> None:
    """The id is the only way a later node continues this conversation, and it was never an input,
    so prose in a log would strand it."""
    run = WorkflowNodeRun(
        id="wf-1",
        node_uid="node-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="gcp",
            integrationInvocationType=ACTION,
            integrationActionExecutionProperties={
                "agentRuntime": ENGINE,
                "message": "hello",
                "userId": "jason",
            },
        ),
    )

    await run_executor(
        module,
        port_client,
        run,
        UNARY_ENGINE,
        send_body={"output": "hi"},
        create=AsyncMock(return_value={"name": f"{ENGINE}/sessions/opened-1"}),
    )

    assert run.output["sessionId"] == "opened-1"
    assert run.output["userId"] == "jason"


async def test_a_session_the_caller_named_is_the_one_used(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        agentRuntime=ENGINE, message="hello", userId="jason", sessionId="given-1"
    )
    create = AsyncMock()

    send = await run_executor(
        module,
        port_client,
        run,
        UNARY_ENGINE,
        send_body={"output": "hi"},
        create=create,
    )

    create.assert_not_awaited()
    assert send.await_args is not None
    assert send.await_args.args[2]["input"]["session_id"] == "given-1"


async def test_no_session_is_opened_for_a_method_that_never_named_one(
    module: Any, port_client: MagicMock
) -> None:
    """`declares` lets an unpublished parameter through for the API to judge, which is right for
    one the caller asked for. An engine publishing no parameters would otherwise be sent a session
    it never asked for."""
    run = make_run(
        agentRuntime=ENGINE, message="hello", classMethod="query", userId="jason"
    )
    create = AsyncMock()

    send = await run_executor(
        module,
        port_client,
        run,
        SILENT_ENGINE,
        send_body={"output": "hi"},
        create=create,
    )

    create.assert_not_awaited()
    assert send.await_args is not None
    assert "session_id" not in send.await_args.args[2]["input"]


async def test_no_session_is_opened_when_no_user_was_named(
    module: Any, port_client: MagicMock
) -> None:
    """The owner is immutable once set, so a session is never opened under the run's own id."""
    run = make_run(agentRuntime=ENGINE, message="hello")
    create = AsyncMock()

    send = await run_executor(
        module,
        port_client,
        run,
        UNARY_ENGINE,
        send_body={"output": "hi"},
        create=create,
    )

    create.assert_not_awaited()
    assert send.await_args is not None
    assert "session_id" not in send.await_args.args[2]["input"]


async def test_what_an_a2a_agent_answered_is_reported(
    module: Any, port_client: MagicMock
) -> None:
    """An A2A send answers under `message` and carries no `output`, so reading only `output`
    reports a send and drops the reply the action was asked for."""
    run = make_run(agentRuntime=ENGINE, message="hello from ocean")

    await run_executor(
        module,
        port_client,
        run,
        A2A_ENGINE,
        send_body={
            "message": {
                "messageId": "30ad2c8b-6a28-4b97-8179-f25c66bb6567",
                "role": "ROLE_AGENT",
                "content": [{"text": "echo: hello from ocean"}],
            }
        },
    )

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert completed["message"].endswith("answered via A2A: echo: hello from ocean")


# One session event, as the events listing answers it.
def turn(author: str, text: str, error: str | None = None) -> dict[str, Any]:
    event: dict[str, Any] = {
        "author": author,
        "timestamp": "2026-12-23T10:00:00Z",
        "content": {"parts": [{"text": text}]},
    }
    if error is not None:
        event["errorMessage"] = error
    return event


async def test_a_send_does_not_read_the_conversation_unless_asked(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        agentRuntime=ENGINE, message="hello", sessionId="s-1", userId="jason"
    )

    # The executor imports the helper into its own namespace, so the patch has to land there.
    spy = AsyncMock(return_value=([], True))
    with patch.object(module, "read_conversation", spy):
        await run_executor(module, port_client, run, ADK_ENGINE)

    spy.assert_not_awaited()
    assert "s-1" in port_client.report_run_completed.await_args.kwargs["message"]


async def test_a_send_asked_for_the_conversation_reports_what_was_said(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        agentRuntime=ENGINE,
        message="hello",
        sessionId="s-1",
        userId="jason",
        includeConversation=True,
    )

    await run_executor(
        module,
        port_client,
        run,
        ADK_ENGINE,
        conversation=([turn("user", "hello"), turn("agent", "hi back")], True),
    )

    message = port_client.report_run_completed.await_args.kwargs["message"]
    assert "user: hello" in message
    assert "agent: hi back" in message


async def test_a_turn_that_failed_says_why_in_the_conversation(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        agentRuntime=ENGINE,
        message="hello",
        sessionId="s-1",
        userId="jason",
        includeConversation=True,
    )

    await run_executor(
        module,
        port_client,
        run,
        ADK_ENGINE,
        conversation=([turn("agent", "", error="model unreachable")], True),
    )

    assert (
        "[model unreachable]"
        in port_client.report_run_completed.await_args.kwargs["message"]
    )


async def test_a_conversation_that_cannot_be_read_still_reports_the_message_as_sent(
    module: Any, port_client: MagicMock
) -> None:
    """The message was delivered before the conversation was asked for, so a read that fails
    afterwards cannot turn a send that worked into a failed run."""
    run = make_run(
        agentRuntime=ENGINE,
        message="hello",
        sessionId="s-1",
        userId="jason",
        includeConversation=True,
    )

    await run_executor(
        module,
        port_client,
        run,
        ADK_ENGINE,
        conversation=http_error({"error": {"message": "no such session"}}),
    )

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert "The conversation was not read" in completed["message"]
    assert "no such session" in completed["message"]


async def test_a_conversation_read_that_outlasted_its_bound_says_so_specifically(
    module: Any, port_client: MagicMock
) -> None:
    """`TimeoutError` is a member of `TRANSPORT_FAILURES`, so the arm that names it has to come
    first or the timeout is reported with the generic "could not read" wording instead.
    """
    run = make_run(
        agentRuntime=ENGINE,
        message="hello",
        sessionId="s-1",
        userId="jason",
        includeConversation=True,
    )

    await run_executor(
        module,
        port_client,
        run,
        ADK_ENGINE,
        conversation=TimeoutError("took too long"),
    )

    message = port_client.report_run_completed.await_args.kwargs["message"]
    assert "outlasted its bound" in message
    assert "Could not read session" not in message


async def test_a_send_with_no_session_has_no_conversation_to_read(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, message="hello", includeConversation=True)
    reads = AsyncMock(return_value=([], True))

    with patch("gcp_core.actions.sessions.read_session_events", reads):
        await run_executor(module, port_client, run, A2A_ENGINE)

    reads.assert_not_awaited()
    assert port_client.report_run_completed.await_args.kwargs["success"] is True


async def test_the_conversation_is_published_for_a_later_step(
    module: Any, port_client: MagicMock
) -> None:
    run = WorkflowNodeRun(
        id="wf-run-1",
        node_uid="node-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="gcp",
            integrationInvocationType=ACTION,
            integrationActionExecutionProperties={
                "agentRuntime": ENGINE,
                "message": "hello",
                "sessionId": "s-1",
                "userId": "jason",
                "includeConversation": True,
            },
        ),
    )

    await run_executor(
        module,
        port_client,
        run,
        ADK_ENGINE,
        conversation=([turn("user", "hello")], True),
    )

    assert run.output["turnCount"] == 1
    assert run.output["turns"] == [
        {"author": "user", "timestamp": "2026-12-23T10:00:00Z", "text": "hello"}
    ]


async def test_an_empty_conversation_is_still_published_as_empty(
    module: Any, port_client: MagicMock
) -> None:
    """A read that found nothing is not the same as no read, and a step branching on whether
    anything was said has to be able to tell them apart."""
    run = WorkflowNodeRun(
        id="wf-run-1",
        node_uid="node-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="gcp",
            integrationInvocationType=ACTION,
            integrationActionExecutionProperties={
                "agentRuntime": ENGINE,
                "message": "hello",
                "sessionId": "s-1",
                "userId": "jason",
                "includeConversation": True,
            },
        ),
    )

    await run_executor(module, port_client, run, ADK_ENGINE, conversation=([], True))

    assert run.output["turnCount"] == 0
    assert run.output["turns"] == []


async def test_a_conversation_asked_for_without_a_session_says_why(
    module: Any, port_client: MagicMock
) -> None:
    """An A2A send is addressed by context rather than by a session, so there is no conversation
    to read. Reporting nothing would leave the caller thinking the agent said nothing.
    """
    run = make_run(agentRuntime=ENGINE, message="hello", includeConversation=True)
    reads = AsyncMock(return_value=([], True))

    with patch("gcp_core.actions.sessions.read_session_events", reads):
        await run_executor(module, port_client, run, A2A_ENGINE)

    reads.assert_not_awaited()
    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert "without a session" in completed["message"]


@pytest.mark.parametrize(
    "code",
    [pytest.param(500, id="server error"), pytest.param(504, id="gateway timeout")],
)
async def test_a_server_error_on_a_send_is_not_a_definite_failure(
    module: Any, port_client: MagicMock, code: int
) -> None:
    """The status came back from a request the server received, so the agent may already have
    run the turn. Reporting it as a definite failure tells the caller a resend is safe.
    """
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.SendAgentMessageIndeterminateError) as error:
        await run_executor(
            module, port_client, run, A2A_ENGINE, send=http_error("upstream", code)
        )

    assert error.value.status_label == "Outcome unknown"


async def test_a_refusal_on_a_send_stays_a_definite_failure(
    module: Any, port_client: MagicMock
) -> None:
    """A 4xx is the agent declining before it acted, which a resend cannot have duplicated."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(
            module, port_client, run, A2A_ENGINE, send=http_error("no such agent", 404)
        )

    assert not isinstance(error.value, module.SendAgentMessageIndeterminateError)
    assert str(error.value).startswith("Could not send a message")


async def test_the_answer_is_published_for_a_later_step(
    module: Any, port_client: MagicMock
) -> None:
    """A workflow step after the send has to be able to read what the agent said."""
    run = WorkflowNodeRun(
        id="wf-run-1",
        node_uid="node-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="gcp",
            integrationInvocationType=ACTION,
            integrationActionExecutionProperties={
                "agentRuntime": ENGINE,
                "message": "hello",
            },
        ),
    )

    await run_executor(
        module,
        port_client,
        run,
        A2A_ENGINE,
        send_body={
            "message": {
                "messageId": "6a1b1f0e-0000-4000-8000-000000000001",
                "role": "ROLE_AGENT",
                "content": [{"text": "the answer"}],
            }
        },
    )

    assert run.output["answer"] == "the answer"


async def test_the_latest_turns_are_the_ones_read_not_the_oldest() -> None:
    """The listing answers oldest-first and caps at 100, so a plain read of a long session would
    report its opening as if it were the conversation that just happened."""
    import gcp_core.actions.sessions as sessions

    page = [
        {"author": "user", "timestamp": "2026-12-21T13:00:00Z"},
        {"author": "model", "timestamp": "2026-12-21T12:00:00Z"},
    ]
    with patch.object(
        sessions, "read_session_events", AsyncMock(return_value=(page, True))
    ) as listing:
        turns, _ = await sessions.read_conversation(ENGINE, "s-1", 100, "tok")

    assert listing.await_args is not None
    assert listing.await_args.args[3] == "timestamp desc"
    # Read newest-first, handed back in the order they were said.
    assert [turn.timestamp for turn in turns] == [
        "2026-12-21T12:00:00Z",
        "2026-12-21T13:00:00Z",
    ]


async def test_a_conversation_longer_than_the_cap_is_marked_truncated(
    module: Any, port_client: MagicMock
) -> None:
    """A step counting turns must be able to tell a short conversation from a cut one."""
    from gcp_core.actions.models import ConversationTurn

    run = WorkflowNodeRun(
        id="wf-run-2",
        node_uid="node-2",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="gcp",
            integrationInvocationType=ACTION,
            integrationActionExecutionProperties={
                "agentRuntime": ENGINE,
                "message": "hello",
                "sessionId": "s-1",
                "userId": "jason",
                "includeConversation": True,
            },
        ),
    )

    with patch.object(
        module,
        "read_conversation",
        AsyncMock(
            return_value=(
                [
                    ConversationTurn(
                        author="user", timestamp="2026-12-21T13:00:00Z", text="hi"
                    )
                ],
                False,
            )
        ),
    ):
        await run_executor(
            module, port_client, run, ADK_ENGINE, send_body={"output": "hi"}
        )

    assert run.output["turnsTruncated"] is True


async def test_a_send_that_fails_names_the_session_it_opened(
    module: Any, port_client: MagicMock
) -> None:
    """Nothing else names it, so the session would stay on the engine out of reach."""
    run = make_run(agentRuntime=ENGINE, message="hello", userId="u-1")

    with patch.object(module, "open_session", AsyncMock(return_value="opened-1")):
        with pytest.raises(module.SendAgentMessageIndeterminateError) as error:
            await run_executor(
                module,
                port_client,
                run,
                ADK_ENGINE,
                send=httpx.ReadTimeout("no answer"),
            )

    assert "opened-1" in str(error.value)
    assert error.value.status_label == "Outcome unknown"


async def test_a_session_the_caller_supplied_is_not_named_again_on_failure(
    module: Any, port_client: MagicMock
) -> None:
    """The caller already has it, and repeating it would read as something this send created."""
    run = make_run(
        agentRuntime=ENGINE, message="hello", sessionId="theirs-1", userId="jason"
    )

    with pytest.raises(module.SendAgentMessageIndeterminateError) as error:
        await run_executor(
            module, port_client, run, ADK_ENGINE, send=httpx.ReadTimeout("no answer")
        )

    assert "The session opened for this send" not in str(error.value)


async def test_a_long_turn_is_cut_to_the_reported_bound() -> None:
    """A turn goes into the run's output and its message, so one runaway reply would crowd out
    every other turn in the conversation."""
    from gcp_core.actions.models import ConversationTurn
    from gcp_core.actions.utils import MAX_AGENT_TEXT_CHARS

    turn = ConversationTurn.from_event(
        {
            "author": "model",
            "timestamp": "2026-12-21T13:00:00Z",
            "content": {"parts": [{"text": "x" * (MAX_AGENT_TEXT_CHARS + 50)}]},
        }
    )

    assert len(turn.text) == MAX_AGENT_TEXT_CHARS


async def test_a_turn_that_said_nothing_is_left_out_of_the_transcript() -> None:
    """An event carries a tool call or a state change as readily as speech, and a bare `author:`
    line reads as the agent having answered with silence."""
    from gcp_core.actions.models import ConversationTurn
    from gcp_core.actions.sessions import transcript

    spoke = ConversationTurn(author="user", timestamp="t1", text="hello")
    silent = ConversationTurn(author="model", timestamp="t2", text="")

    assert transcript([spoke, silent]) == "user: hello"


async def test_an_agent_that_fails_inside_a_2xx_still_names_the_session_it_opened(
    module: Any, port_client: MagicMock
) -> None:
    """`:streamQuery` reports a failure in a successful response, so the send returns and the run
    fails afterwards. The session is just as orphaned as when the transport raises."""
    run = make_run(agentRuntime=ENGINE, message="hello", userId="u-1")

    with patch.object(module, "open_session", AsyncMock(return_value="opened-2")):
        with pytest.raises(module.AgentRuntimeError) as error:
            await run_executor(
                module,
                port_client,
                run,
                ADK_ENGINE,
                send_body={"error": {"message": "the model refused"}},
            )

    message = str(error.value)
    assert "the model refused" in message
    assert "opened-2" in message


async def test_a_task_that_ends_failed_still_names_the_session_it_opened(
    module: Any, port_client: MagicMock
) -> None:
    """The send worked and the task carries the failure, which is the other way the run fails
    after a session was opened."""
    run = make_run(agentRuntime=ENGINE, message="hello", userId="u-1")

    with patch.object(module, "open_session", AsyncMock(return_value="opened-3")):
        with pytest.raises(module.AgentTaskFailedError) as error:
            await run_executor(
                module,
                port_client,
                run,
                ADK_ENGINE,
                send_body={
                    "task": {
                        "id": "t-9",
                        "status": {"state": "TASK_STATE_FAILED"},
                    }
                },
            )

    assert "opened-3" in str(error.value)


async def test_an_unreadable_answer_is_logged_rather_than_dropped_silently(
    module: Any, port_client: MagicMock
) -> None:
    """The run reports a send with no answer, so without a log nothing records that the agent
    did answer and that this action could not read it."""
    run = make_run(agentRuntime=ENGINE, message="hello")

    with patch.object(module.logger, "warning") as warned:
        await run_executor(
            module,
            port_client,
            run,
            A2A_ENGINE,
            send_body={"message": {"content": "not a list of parts"}},
        )

    assert warned.called
    assert "cannot read" in warned.call_args.args[0]


async def test_a_cut_transcript_says_so_in_the_run_message(
    module: Any, port_client: MagicMock
) -> None:
    """An action run has no output, so the message is the only place the caller would learn the
    conversation was cut."""
    from gcp_core.actions.models import ConversationTurn

    run = make_run(
        agentRuntime=ENGINE,
        message="hello",
        sessionId="s-1",
        userId="jason",
        includeConversation=True,
    )
    turn = ConversationTurn(author="user", timestamp="t1", text="hello")

    with patch.object(
        module, "read_conversation", AsyncMock(return_value=([turn], False))
    ):
        await run_executor(
            module, port_client, run, ADK_ENGINE, send_body={"output": "hi"}
        )

    assert (
        "latest turns only"
        in port_client.report_run_completed.await_args.kwargs["message"]
    )


async def test_a_failed_session_read_is_definite_not_unknown(
    module: Any, port_client: MagicMock
) -> None:
    """Nothing was sent yet, so the send cannot have half-happened. Reporting the outcome as
    unknown would tell the caller to go and check whether a message arrived."""
    run = make_run(
        agentRuntime=ENGINE, message="hello", sessionId="s-1", userId="jason"
    )

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(
            module, port_client, run, ADK_ENGINE, session=httpx.ReadTimeout("no answer")
        )

    assert not isinstance(error.value, module.SendAgentMessageIndeterminateError)
    assert "unknown" not in str(error.value).lower()
