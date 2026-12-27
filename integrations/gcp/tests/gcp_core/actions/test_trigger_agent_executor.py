import asyncio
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

from gcp_core.actions.exceptions import (
    AccessTokenError,
    AgentGoneError,
    AgentRuntimeError,
    AgentTaskFailedError,
    MissingAccessTokenError,
    TaskNotFoundError,
)
from gcp_core.actions.models import AgentReply, AgentRuntimeEngine, AgentSession

ACTION = "trigger_agent"
ENGINE = "projects/308151239094/locations/us-east1/reasoningEngines/4908008800159531008"


def method(name: str, api_mode: str, *properties: str) -> dict[str, Any]:
    """A class method as an agent publishes it."""
    return {
        "name": name,
        "api_mode": api_mode,
        "parameters": {"properties": {p: {"type": "string"} for p in properties}},
    }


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
SILENT_ENGINE = {"spec": {"agentFramework": "custom"}}
NO_MESSAGE_ENGINE = {
    "spec": {"classMethods": [method("register_feedback", "", "feedback")]}
}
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
    """Import after the context fixture, because the module reads Ocean's config."""
    import gcp_core.actions.trigger_agent_executor

    return gcp_core.actions.trigger_agent_executor


@pytest.fixture(autouse=True)
def on_the_worker(module: Any) -> Generator[AsyncMock, None, None]:
    """Run each turn on the worker, so a test sees its failure raised."""
    counted = AsyncMock()
    with (
        patch.object(module, "MAX_WAITING_RUNS", 0),
        patch.object(module, "count_call", counted),
    ):
        yield counted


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


def make_node_run(**execution_properties: Any) -> WorkflowNodeRun:
    return WorkflowNodeRun(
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
                "prompt": "hello",
                **execution_properties,
            },
        ),
    )


def ended(task_id: str, context_id: str = "ctx-1") -> dict[str, Any]:
    return {
        "task": {
            "id": task_id,
            "contextId": context_id,
            "status": {"state": "TASK_STATE_COMPLETED"},
        }
    }


def http_error(
    body: Any,
    status_code: int = 404,
    prefix: str = "Could not reach the agent runtime",
) -> AgentRuntimeError:
    """What `agent_runtime` raises for a refusal."""
    response = httpx.Response(
        status_code, json=body, request=httpx.Request("GET", "https://x")
    )
    return AgentRuntimeError.from_response(response, prefix)


def read_as(parse: Any, outcome: Any) -> Any:
    """What a read answers with once it is parsed."""
    if isinstance(outcome, list):
        return [read_as(parse, one) for one in outcome]
    return parse(outcome) if isinstance(outcome, dict) else outcome


async def run_executor(
    module: Any,
    port_client: MagicMock,
    run: Any,
    engine: Any,
    send: Any = None,
    send_body: Any = {},
    session: Any = None,
    opened: Any = None,
    conversation: Any = None,
    task: Any = None,
) -> Any:
    """Run the action with every call to Google answered by the given values."""

    def answering(outcome: Any) -> AsyncMock:
        if isinstance(outcome, Exception | list):
            return AsyncMock(side_effect=outcome)
        return AsyncMock(return_value=outcome)

    body = send_body if isinstance(send_body, str) else json.dumps(send_body)
    deadline = asyncio.get_running_loop().time() + 60
    send_mock = answering(send or (body, deadline))
    events = conversation if conversation is not None else ([], True)
    with (
        patch("gcp_core.actions.abstract_executor.ocean") as mock_ocean,
        patch.object(
            module,
            "read_engine",
            answering(read_as(AgentRuntimeEngine.model_validate, engine)),
        ),
        patch.object(module, "send_message", send_mock),
        patch.object(module, "open_session", opened or answering("opened-1")),
        patch.object(
            module,
            "read_task",
            answering(
                read_as(
                    AgentReply.from_task,
                    task or AssertionError("no task read was expected"),
                )
            ),
        ),
        patch("gcp_core.actions.agent_runtime.read_session_events", answering(events)),
        patch.object(
            module,
            "read_session",
            answering(
                read_as(
                    AgentSession.model_validate,
                    {"userId": "jason"} if session is None else session,
                )
            ),
        ),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        await module.TriggerAgentExecutor().execute(run)
    return send_mock


async def test_an_agent_that_streams_is_reached_through_stream_query(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    send = await run_executor(module, port_client, run, ADK_ENGINE)

    name, endpoint, payload, token, _, _ = send.await_args.args
    assert name == ENGINE
    assert endpoint == ":streamQuery"
    assert payload == {
        "classMethod": "async_stream_query",
        "input": {
            "message": "hello",
            "user_id": "run-123",
            "session_id": "opened-1",
        },
    }
    assert token == "tok"


async def test_an_agent_that_speaks_a2a_is_reached_through_message_send(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run()

    send = await run_executor(
        module,
        port_client,
        run,
        A2A_ENGINE,
        send_body={
            "task": {"id": "task-1", "status": {"state": "TASK_STATE_SUBMITTED"}}
        },
        task={
            "id": "task-1",
            "status": {"state": "TASK_STATE_COMPLETED"},
            "artifacts": [{"parts": [{"text": "done"}]}],
        },
    )

    _, endpoint, payload, *_ = send.await_args.args
    assert endpoint == "/a2a/v1/message:send"
    assert payload["message"]["role"] == "ROLE_USER"
    assert payload["message"]["content"] == [{"text": "hello"}]
    assert payload["message"]["messageId"]
    assert payload["configuration"] == {"blocking": False}
    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["message"] == f"Agent runtime {ENGINE} replied: done"
    assert run.output["taskId"] == "task-1"
    assert run.output["state"] == "TASK_STATE_COMPLETED"


def carded(*versions: str, binding: str = "HTTP+JSON") -> dict[str, Any]:
    interfaces = [
        {"protocolBinding": binding, "protocolVersion": version} for version in versions
    ]
    return {
        "spec": A2A_ENGINE["spec"] | {"agentCard": {"supportedInterfaces": interfaces}}
    }


@pytest.mark.parametrize(
    "engine, newer",
    [
        pytest.param(carded("1.0"), True, id="only the newer version"),
        pytest.param(carded("0.3", "1.0"), True, id="both versions"),
        pytest.param(carded("0.3"), False, id="only the older version"),
        pytest.param(carded("1.0", binding="GRPC"), False, id="not over REST"),
        pytest.param(
            {"spec": A2A_ENGINE["spec"] | {"agentCard": {"protocolVersion": "0.3.0"}}},
            False,
            id="an older card",
        ),
        pytest.param(A2A_ENGINE, False, id="no card"),
    ],
)
async def test_a_prompt_is_sent_in_the_version_the_agent_speaks(
    module: Any, port_client: MagicMock, engine: dict[str, Any], newer: bool
) -> None:
    send = await run_executor(
        module, port_client, make_node_run(), engine, send_body=ended("t-1")
    )

    assert send.await_args is not None
    _, endpoint, payload, *_ = send.await_args.args
    prompt = [{"text": "hello"}]
    if newer:
        assert endpoint == "/a2a/message:send"
        assert payload["message"]["parts"] == prompt
        assert payload["configuration"] == {"returnImmediately": True}
        assert send.await_args.kwargs["headers"] == {"A2A-Version": "1.0"}
    else:
        assert endpoint == "/a2a/v1/message:send"
        assert payload["message"]["content"] == prompt
        assert payload["configuration"] == {"blocking": False}
        assert send.await_args.kwargs["headers"] == {}


async def test_an_agent_publishing_only_the_unary_method_is_reached_through_query(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run()

    send = await run_executor(
        module, port_client, run, UNARY_ENGINE, send_body={"output": "the answer"}
    )

    _, endpoint, payload, *_ = send.await_args.args
    assert endpoint == ":query"
    assert payload["classMethod"] == "query"
    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["message"] == f"Agent runtime {ENGINE} replied: the answer"
    assert completed["status_label"] == "Agent replied"
    assert run.output["answer"] == "the answer"


async def test_the_transport_is_pinned_to_the_api_mode_values(module: Any) -> None:
    assert module.A2A_API_MODE == "a2a_extension"
    assert module.STREAMING_API_MODES == frozenset({"stream", "async_stream"})


async def test_an_agent_publishing_nothing_is_refused_by_name(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, SILENT_ENGINE)

    assert "publishes no method list" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


async def test_a_class_method_that_takes_no_message_is_refused(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        agentRuntime=ENGINE,
        prompt="hello",
        classMethod="streaming_agent_run_with_events",
    )

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, ADK_ENGINE)

    assert "takes no message" in str(error.value)


async def test_a_class_method_naming_an_a2a_method_is_refused(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello", classMethod="on_message_send")
    send = AsyncMock(return_value=None)

    with (
        patch("gcp_core.actions.abstract_executor.ocean") as mock_ocean,
        patch.object(
            module,
            "read_engine",
            AsyncMock(return_value=AgentRuntimeEngine.model_validate(A2A_ENGINE)),
        ),
        patch.object(module, "send_message", send),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.AgentNotTriggerableError):
            await module.TriggerAgentExecutor().execute(run)

    send.assert_not_awaited()


@pytest.mark.parametrize("field", ["sessionId", "userId"])
async def test_a_session_input_is_refused_on_a2a_rather_than_dropped(
    module: Any, port_client: MagicMock, field: str
) -> None:
    extra = {field: "x"} if field == "userId" else {field: "x", "userId": "someone"}
    run = make_run(agentRuntime=ENGINE, prompt="hello", **extra)

    with pytest.raises(module.SessionNotSupportedError) as error:
        await run_executor(module, port_client, run, A2A_ENGINE)

    assert field in str(error.value)


async def test_a_session_the_user_cannot_address_is_refused_before_the_send(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        agentRuntime=ENGINE, prompt="hello", sessionId="sess-1", userId="not-the-owner"
    )
    send = AsyncMock(return_value=None)

    with (
        patch("gcp_core.actions.abstract_executor.ocean") as mock_ocean,
        patch.object(
            module,
            "read_engine",
            AsyncMock(return_value=AgentRuntimeEngine.model_validate(ADK_ENGINE)),
        ),
        patch.object(module, "send_message", send),
        patch.object(
            module,
            "read_session",
            AsyncMock(return_value=AgentSession(userId="someone-else")),
        ),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.SessionNotFoundError) as error:
            await module.TriggerAgentExecutor().execute(run)

    assert "not-the-owner" in str(error.value)
    assert "someone-else" not in str(error.value)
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
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    with pytest.raises(AgentTaskFailedError):
        await run_executor(module, port_client, run, ADK_ENGINE, send_body=body)

    port_client.report_run_completed.assert_not_awaited()


async def test_an_empty_stream_query_body_is_not_reported_as_a_delivered_message(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(module, port_client, run, ADK_ENGINE, send_body="")

    assert "returned an empty response" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


async def test_a_body_that_does_not_parse_is_the_answer(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run()

    await run_executor(
        module, port_client, run, ADK_ENGINE, send_body="chunk one\nchunk two"
    )

    assert run.output["answer"] == "chunk one\nchunk two"


async def test_a_stream_of_the_agent_s_own_shape_is_the_answer(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run()

    await run_executor(
        module,
        port_client,
        run,
        ADK_ENGINE,
        send_body='{"chunk": "one"}\n{"done": true}\n',
    )

    assert run.output["answer"] == '{"chunk": "one"}\n{"done": true}'


async def test_the_ids_are_published_for_a_later_step(
    module: Any, port_client: MagicMock
) -> None:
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
                "prompt": "hello",
            },
        ),
    )

    await run_executor(
        module,
        port_client,
        run,
        A2A_ENGINE,
        send_body={
            "task": {
                "id": "task-1",
                "contextId": "ctx-1",
                "status": {"state": "TASK_STATE_COMPLETED"},
            }
        },
    )

    assert run.output == {
        "agentRuntime": ENGINE,
        "transport": "A2A",
        "state": "TASK_STATE_COMPLETED",
        "taskId": "task-1",
        "contextId": "ctx-1",
    }


async def test_an_action_run_has_no_output_to_publish_to(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    await run_executor(module, port_client, run, A2A_ENGINE, send_body=ended("task-1"))

    assert port_client.report_run_completed.await_args.kwargs["success"] is True


@pytest.mark.parametrize(
    "properties",
    [
        pytest.param({"prompt": "hello"}, id="no agentRuntime"),
        pytest.param({"agentRuntime": ENGINE}, id="no prompt"),
        pytest.param({"agentRuntime": ENGINE, "prompt": ""}, id="empty prompt"),
        pytest.param(
            {"agentRuntime": "not-a-name", "prompt": "x"}, id="not a resource name"
        ),
        pytest.param(
            {"agentRuntime": ENGINE, "prompt": "x", "timeoutSeconds": 0},
            id="a timeout below one second",
        ),
        pytest.param(
            {"agentRuntime": ENGINE, "prompt": "x", "timeoutSeconds": 999999},
            id="a timeout past the ceiling",
        ),
    ],
)
async def test_invalid_inputs_fail_before_any_call(
    module: Any, port_client: MagicMock, properties: dict[str, Any]
) -> None:
    run = make_run(**properties)
    read = AsyncMock()

    with (
        patch("gcp_core.actions.abstract_executor.ocean") as mock_ocean,
        patch.object(module, "read_engine", read),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(InvalidActionParametersError):
            await module.TriggerAgentExecutor().execute(run)

    read.assert_not_awaited()


async def test_the_timeout_input_overrides_the_action_s_own_bound(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello", timeoutSeconds=42)

    send = await run_executor(module, port_client, run, ADK_ENGINE)

    assert send.await_args.args[4] == 42.0


async def test_runs_on_one_session_are_queued_together(module: Any) -> None:
    executor = module.TriggerAgentExecutor()

    assert (
        await executor._get_partition_key(
            make_run(agentRuntime=ENGINE, prompt="x", sessionId="s", userId="u")
        )
        == "s"
    )
    assert (
        await executor._get_partition_key(make_run(agentRuntime=ENGINE, prompt="x"))
        is None
    )


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(http_error({"error": {"message": "denied"}}, 403), id="refused"),
    ],
)
async def test_a_failed_engine_read_is_reported_not_raised_raw(
    module: Any, port_client: MagicMock, failure: Exception
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    with pytest.raises(module.AgentRuntimeError):
        await run_executor(module, port_client, run, failure)


async def test_a_credential_failure_is_typed_not_raised_raw(
    module: Any, port_client: MagicMock
) -> None:
    from google.auth import exceptions as auth_exceptions

    run = make_run(agentRuntime=ENGINE, prompt="hello")
    read = AsyncMock()

    with (
        patch("gcp_core.actions.abstract_executor.ocean") as mock_ocean,
        patch.object(module, "read_engine", read),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(side_effect=auth_exceptions.RefreshError("503")),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(AccessTokenError):
            await module.TriggerAgentExecutor().execute(run)

    read.assert_not_awaited()


async def test_a_credential_yielding_no_token_is_typed(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    with (
        patch("gcp_core.actions.abstract_executor.ocean") as mock_ocean,
        patch.object(module, "read_engine", AsyncMock()),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value=None),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(MissingAccessTokenError):
            await module.TriggerAgentExecutor().execute(run)


async def test_an_answer_does_not_cost_the_run_its_session(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run(sessionId="sess-1", userId="jason")

    await run_executor(
        module, port_client, run, UNARY_ENGINE, send_body={"output": "the answer"}
    )

    assert run.output["sessionId"] == "sess-1"
    assert run.output["answer"] == "the answer"


@pytest.mark.parametrize("value", [42, 42.0])
async def test_a_numeric_input_takes_what_port_sends_it(
    module: Any, port_client: MagicMock, value: Any
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello", timeoutSeconds=value)

    send = await run_executor(module, port_client, run, ADK_ENGINE)

    assert send.await_args.args[4] == 42.0


async def test_the_pair_is_proved_whatever_the_engine_publishes(
    module: Any, port_client: MagicMock
) -> None:
    checked = AsyncMock(return_value=AgentSession(userId="jason"))
    run = make_run(
        agentRuntime=ENGINE,
        prompt="hello",
        sessionId="s-1",
        userId="jason",
    )

    with (
        patch("gcp_core.actions.abstract_executor.ocean") as mock_ocean,
        patch.object(
            module,
            "read_engine",
            AsyncMock(return_value=AgentRuntimeEngine.model_validate(UNARY_ENGINE)),
        ),
        patch.object(
            module, "send_message", AsyncMock(return_value=('{"output": "hi"}', 0.0))
        ),
        patch.object(module, "read_session", checked),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        await module.TriggerAgentExecutor().execute(run)

    assert checked.await_args is not None
    assert checked.await_args.args[1] == "s-1"
    assert port_client.report_run_completed.await_args.kwargs["success"] is True


async def test_the_user_the_message_was_sent_as_is_published(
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
                "prompt": "hello",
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
                "prompt": "hello",
            },
        ),
    )

    await run_executor(module, port_client, run, A2A_ENGINE, send_body=ended("t-1"))

    assert "userId" not in run.output
    assert run.output["taskId"] == "t-1"


async def test_a_context_reaches_the_agent_inside_the_message(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello", contextId="ctx-1")

    send = await run_executor(
        module, port_client, run, A2A_ENGINE, send_body=ended("t-1")
    )

    assert send.await_args is not None
    assert send.await_args.args[2] == {
        "message": {
            "role": "ROLE_USER",
            "messageId": send.await_args.args[2]["message"]["messageId"],
            "content": [{"text": "hello"}],
            "contextId": "ctx-1",
        },
        "configuration": {"blocking": False},
    }


async def test_no_context_sends_no_context_key(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    send = await run_executor(
        module, port_client, run, A2A_ENGINE, send_body=ended("t-1")
    )

    assert send.await_args is not None
    assert "contextId" not in send.await_args.args[2]["message"]


async def test_a_context_is_refused_where_it_cannot_act(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello", contextId="ctx-1")
    send = AsyncMock()

    with (
        patch("gcp_core.actions.abstract_executor.ocean") as mock_ocean,
        patch.object(
            module,
            "read_engine",
            AsyncMock(return_value=AgentRuntimeEngine.model_validate(UNARY_ENGINE)),
        ),
        patch.object(module, "send_message", send),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.SessionNotSupportedError):
            await module.TriggerAgentExecutor().execute(run)

    send.assert_not_awaited()


async def test_the_context_sent_is_published_when_no_task_comes_back(
    module: Any, port_client: MagicMock
) -> None:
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
                "prompt": "hello",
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
                "prompt": "hello",
                "contextId": "ctx-1",
            },
        ),
    )

    await run_executor(
        module,
        port_client,
        run,
        A2A_ENGINE,
        send_body=ended("t-1", "ctx-from-agent"),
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
    run = make_run(agentRuntime=ENGINE, prompt="hello", **properties)

    key = await module.TriggerAgentExecutor()._get_partition_key(run)

    assert key == expected


async def test_the_refusal_names_no_route_the_override_also_refuses(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, NO_MESSAGE_ENGINE)

    assert "another name" not in str(error.value)
    assert "takes a message" in str(error.value)
    assert "register_feedback" in str(error.value)


async def test_a_named_method_is_sent_even_when_the_spec_lists_none(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        agentRuntime=ENGINE, prompt="hello", classMethod="query", userId="jason"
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
    run = make_run(agentRuntime=ENGINE, prompt="hello", userId="jason")

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, SILENT_ENGINE)

    assert "classMethod is required" in str(error.value)


async def test_api_mode_sends_a_named_method_to_the_streaming_endpoint(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        agentRuntime=ENGINE,
        prompt="hello",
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
    run = make_run(
        agentRuntime=ENGINE, prompt="hello", classMethod="query", apiMode="stream"
    )

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, ADK_ENGINE)

    assert "only supported for agents that publish no method list" in str(error.value)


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
    run = make_run(agentRuntime=ENGINE, prompt="hello", **properties)
    read = AsyncMock()

    with (
        patch("gcp_core.actions.abstract_executor.ocean") as mock_ocean,
        patch.object(module, "read_engine", read),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(InvalidActionParametersError):
            await module.TriggerAgentExecutor().execute(run)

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
    ],
)
async def test_a_session_that_cannot_be_proved_stops_the_send(
    module: Any, port_client: MagicMock, failure: Exception, expected_detail: str
) -> None:
    run = make_run(
        agentRuntime=ENGINE, prompt="hello", sessionId="sess-1", userId="jason"
    )
    send = AsyncMock()

    with (
        patch("gcp_core.actions.abstract_executor.ocean") as mock_ocean,
        patch.object(
            module,
            "read_engine",
            AsyncMock(return_value=AgentRuntimeEngine.model_validate(ADK_ENGINE)),
        ),
        patch.object(module, "send_message", send),
        patch.object(module, "read_session", AsyncMock(side_effect=failure)),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(module.AgentRuntimeError) as error:
            await module.TriggerAgentExecutor().execute(run)

    assert "sess-1" in str(error.value)
    assert expected_detail in str(error.value)
    send.assert_not_awaited()


async def test_a_named_method_the_engine_publishes_overrides_the_engine_ordering(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello", classMethod="stream_query")

    send = await run_executor(module, port_client, run, ADK_ENGINE)

    _, endpoint, payload, *_ = send.await_args.args
    assert payload["classMethod"] == "stream_query"
    assert endpoint == module.STREAM_QUERY_ENDPOINT


async def test_naming_a_method_the_engine_lacks_is_answered_with_the_ones_it_has(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello", classMethod="no_such_method")

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, ADK_ENGINE)

    assert "no method named 'no_such_method'" in str(error.value)
    assert "stream_query" in str(error.value)


async def test_a_refused_send_carries_the_api_s_own_message(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello")
    refusal = http_error(
        {"error": {"code": 429, "message": "Quota exceeded for requests"}},
        status_code=429,
    )

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(module, port_client, run, ADK_ENGINE, send=refusal)

    assert "Quota exceeded for requests" in str(error.value)


BARE_ENGINE = {"spec": {"classMethods": [method("only_message", "", "message")]}}


async def test_a_method_declaring_only_a_message_is_sent_only_a_message(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    send = await run_executor(
        module, port_client, run, BARE_ENGINE, send_body={"output": "bare"}
    )

    _, _, payload, *_ = send.await_args.args
    assert payload["input"] == {"message": "hello"}


@pytest.mark.parametrize(
    "properties, refused",
    [
        pytest.param(
            {"sessionId": "s-1", "userId": "jason"}, "sessionId", id="session"
        ),
        pytest.param({"userId": "jason"}, "userId", id="user"),
    ],
)
async def test_an_input_the_method_cannot_take_is_refused_rather_than_dropped(
    module: Any,
    port_client: MagicMock,
    properties: dict[str, Any],
    refused: str,
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello", **properties)

    with pytest.raises(module.SessionNotSupportedError) as error:
        await run_executor(module, port_client, run, BARE_ENGINE)

    assert f"does not take {refused}" in str(error.value)


def test_a_schema_naming_its_parameters_only_in_required_is_read(module: Any) -> None:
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
    engine = {"spec": {"classMethods": [method("async_query", "async", "message")]}}
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    with pytest.raises(module.AgentNotTriggerableError) as error:
        await run_executor(module, port_client, run, engine)

    assert "async" in str(error.value)


async def test_a_method_that_publishes_no_parameters_is_not_refused_for_it(
    module: Any, port_client: MagicMock
) -> None:
    engine = {"spec": {"classMethods": [{"name": "run", "api_mode": ""}]}}
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    send = await run_executor(module, port_client, run, engine)

    assert send.await_args is not None
    _, _, payload, *_ = send.await_args.args
    assert payload["input"] == {"message": "hello"}
    assert port_client.report_run_completed.await_args.kwargs["success"] is True


async def test_a_user_the_method_never_took_is_not_published_for_a_later_step(
    module: Any, port_client: MagicMock
) -> None:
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
                "prompt": "hello",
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
    run = make_run(agentRuntime=ENGINE, prompt="hello", userId="jason")
    opened = AsyncMock(return_value="opened-1")

    send = await run_executor(
        module,
        port_client,
        run,
        UNARY_ENGINE,
        send_body={"output": "hi"},
        opened=opened,
    )

    opened.assert_awaited_once_with(ENGINE, "jason", "tok")
    assert send.await_args is not None
    assert send.await_args.args[2]["input"]["session_id"] == "opened-1"


async def test_an_opened_session_is_published_for_a_later_step(
    module: Any, port_client: MagicMock
) -> None:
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
                "prompt": "hello",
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
    )

    assert run.output["sessionId"] == "opened-1"
    assert run.output["userId"] == "jason"


async def test_a_session_the_caller_named_is_the_one_used(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        agentRuntime=ENGINE, prompt="hello", userId="jason", sessionId="given-1"
    )
    opened = AsyncMock()

    send = await run_executor(
        module,
        port_client,
        run,
        UNARY_ENGINE,
        send_body={"output": "hi"},
        opened=opened,
    )

    opened.assert_not_awaited()
    assert send.await_args is not None
    assert send.await_args.args[2]["input"]["session_id"] == "given-1"


async def test_no_session_is_opened_for_a_method_that_never_named_one(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        agentRuntime=ENGINE, prompt="hello", classMethod="query", userId="jason"
    )
    opened = AsyncMock()

    send = await run_executor(
        module,
        port_client,
        run,
        SILENT_ENGINE,
        send_body={"output": "hi"},
        opened=opened,
    )

    opened.assert_not_awaited()
    assert send.await_args is not None
    assert "session_id" not in send.await_args.args[2]["input"]


async def test_a_session_is_opened_under_the_run_when_no_user_was_named(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run()
    opened = AsyncMock(return_value="opened-1")

    await run_executor(
        module,
        port_client,
        run,
        UNARY_ENGINE,
        send_body={"output": "hi"},
        opened=opened,
    )

    opened.assert_awaited_once_with(ENGINE, "wf-run-1", "tok")
    assert run.output["sessionId"] == "opened-1"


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
    run = make_node_run(sessionId="s-1", userId="jason")

    spy = AsyncMock(return_value=([], True))
    with patch.object(module, "read_conversation", spy):
        await run_executor(module, port_client, run, ADK_ENGINE)

    spy.assert_not_awaited()
    assert "turns" not in run.output


async def test_a_send_asked_for_the_conversation_publishes_what_was_said(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run(sessionId="s-1", userId="jason", includeConversation=True)

    await run_executor(
        module,
        port_client,
        run,
        ADK_ENGINE,
        conversation=([turn("agent", "hi back"), turn("user", "hello")], True),
    )

    assert [(t["author"], t["text"]) for t in run.output["turns"]] == [
        ("user", "hello"),
        ("agent", "hi back"),
    ]
    assert (
        port_client.report_run_completed.await_args.kwargs["message"]
        == f"Agent runtime {ENGINE} replied: {{}}"
    )


async def test_a_turn_that_failed_says_why_in_the_conversation(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run(sessionId="s-1", userId="jason", includeConversation=True)

    await run_executor(
        module,
        port_client,
        run,
        ADK_ENGINE,
        conversation=([turn("agent", "", error="model unreachable")], True),
    )

    assert run.output["turns"][0]["text"] == "[model unreachable]"


async def test_a_conversation_that_cannot_be_read_still_reports_the_message_as_sent(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run(sessionId="s-1", userId="jason", includeConversation=True)

    await run_executor(
        module,
        port_client,
        run,
        ADK_ENGINE,
        conversation=http_error({"error": {"message": "no such session"}}),
    )

    assert port_client.report_run_completed.await_args.kwargs["success"] is True
    assert "turnCount" not in run.output


async def test_a_send_with_no_session_has_no_conversation_to_read(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello", includeConversation=True)
    reads = AsyncMock(return_value=([], True))

    with patch("gcp_core.actions.agent_runtime.read_session_events", reads):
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
                "prompt": "hello",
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
                "prompt": "hello",
                "sessionId": "s-1",
                "userId": "jason",
                "includeConversation": True,
            },
        ),
    )

    await run_executor(module, port_client, run, ADK_ENGINE, conversation=([], True))

    assert run.output["turnCount"] == 0
    assert run.output["turns"] == []


async def test_a_conversation_asked_for_without_a_session_publishes_none(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run(includeConversation=True)
    reads = AsyncMock(return_value=([], True))

    with patch("gcp_core.actions.agent_runtime.read_session_events", reads):
        await run_executor(module, port_client, run, A2A_ENGINE)

    reads.assert_not_awaited()
    assert port_client.report_run_completed.await_args.kwargs["success"] is True
    assert "turnCount" not in run.output


@pytest.mark.parametrize(
    "code",
    [pytest.param(500, id="server error"), pytest.param(504, id="gateway timeout")],
)
async def test_a_server_error_on_a_send_raises_the_runtime_error(
    module: Any, port_client: MagicMock, code: int
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(
            module,
            port_client,
            run,
            A2A_ENGINE,
            send=http_error(
                "upstream",
                code,
                f"Could not send a prompt to agent runtime '{ENGINE}' via A2A",
            ),
        )

    assert str(error.value).startswith("Could not send a prompt")
    assert error.value.status_label == "Trigger failed"


async def test_a_refusal_on_a_send_raises_the_runtime_error(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(
            module,
            port_client,
            run,
            A2A_ENGINE,
            send=http_error(
                "no such agent",
                404,
                f"Could not send a prompt to agent runtime '{ENGINE}' via A2A",
            ),
        )

    assert str(error.value).startswith("Could not send a prompt")


async def test_the_answer_is_published_for_a_later_step(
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
                "prompt": "hello",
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
    import gcp_core.actions.agent_runtime as sessions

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
    assert [turn.timestamp for turn in turns] == [
        "2026-12-21T12:00:00Z",
        "2026-12-21T13:00:00Z",
    ]


async def test_a_conversation_longer_than_the_cap_is_marked_truncated(
    module: Any, port_client: MagicMock
) -> None:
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
                "prompt": "hello",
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


async def test_a_long_turn_is_cut_to_the_reported_bound() -> None:
    from gcp_core.actions.models import ConversationTurn
    from gcp_core.actions.models import MAX_REPLY_IN_MESSAGE

    turn = ConversationTurn.from_event(
        {
            "author": "model",
            "timestamp": "2026-12-21T13:00:00Z",
            "content": {"parts": [{"text": "x" * (MAX_REPLY_IN_MESSAGE + 50)}]},
        }
    )

    assert turn.text.startswith("x" * MAX_REPLY_IN_MESSAGE + "\n")
    assert turn.text.endswith("[reply cut at 2000 of 2050 characters]")


async def test_an_agent_that_fails_inside_a_2xx_raises_its_own_error_unchanged(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello", userId="u-1")

    with pytest.raises(AgentTaskFailedError) as error:
        await run_executor(
            module,
            port_client,
            run,
            ADK_ENGINE,
            send_body={"error": {"message": "the model refused"}},
        )

    assert str(error.value) == (
        f"Agent runtime '{ENGINE}' answered with an error: the model refused "
        "(sessionId: opened-1)"
    )


async def test_a_task_that_ends_failed_fails_the_run(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    with pytest.raises(AgentTaskFailedError) as error:
        await run_executor(
            module,
            port_client,
            run,
            A2A_ENGINE,
            send_body={"task": {"id": "t-9", "status": {"state": "TASK_STATE_FAILED"}}},
        )

    assert "TASK_STATE_FAILED" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


async def test_an_unreadable_answer_is_reported_as_one(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    with pytest.raises(module.AgentRuntimeError, match="unexpected response"):
        await run_executor(
            module,
            port_client,
            run,
            A2A_ENGINE,
            send_body={"message": {"content": "not a list of parts"}},
        )


async def test_an_action_run_is_told_what_the_agent_answered(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    await run_executor(
        module,
        port_client,
        run,
        UNARY_ENGINE,
        send_body={"output": "the capital is Paris"},
    )

    message = port_client.report_run_completed.call_args.kwargs["message"]
    assert "the capital is Paris" in message


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(AgentRuntimeError("no answer"), id="no answer"),
        pytest.param(TimeoutError(), id="bound"),
    ],
)
async def test_a_conversation_that_cannot_be_read_does_not_fail_a_delivered_send(
    module: Any, port_client: MagicMock, failure: Exception
) -> None:
    run = make_node_run(sessionId="s-1", userId="jason", includeConversation=True)

    await run_executor(
        module,
        port_client,
        run,
        UNARY_ENGINE,
        send_body={"output": "the answer"},
        conversation=failure,
    )

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert "turnCount" not in run.output


async def test_an_action_run_is_given_the_session_it_can_continue_in(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello", userId="jason")

    await run_executor(
        module,
        port_client,
        run,
        UNARY_ENGINE,
        send_body={"output": "the answer"},
    )

    message = port_client.report_run_completed.await_args.kwargs["message"]
    assert "opened-1" in message
    assert "jason" in message


async def test_an_action_run_is_given_the_task_it_can_poll_or_cancel(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, prompt="hello")

    await run_executor(
        module,
        port_client,
        run,
        A2A_ENGINE,
        send_body={
            "task": {
                "id": "t-1",
                "contextId": "ctx-1",
                "status": {"state": "TASK_STATE_INPUT_REQUIRED"},
            }
        },
    )

    message = port_client.report_run_completed.await_args.kwargs["message"]
    assert "t-1" in message
    assert "ctx-1" in message


WORKING = {"id": "t-1", "contextId": "ctx-1", "status": {"state": "TASK_STATE_WORKING"}}
FINISHED = {
    "id": "t-1",
    "contextId": "ctx-1",
    "status": {"state": "TASK_STATE_COMPLETED"},
    "artifacts": [{"parts": [{"text": "the result"}]}],
}


@pytest.fixture
def slept() -> Generator[list[float], None, None]:
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    with patch("asyncio.sleep", sleep):
        yield waits


async def test_a_task_is_waited_on_until_it_ends(
    module: Any, port_client: MagicMock, slept: list[float]
) -> None:
    run = make_node_run()

    await run_executor(
        module,
        port_client,
        run,
        A2A_ENGINE,
        send_body={"task": WORKING},
        task=[TaskNotFoundError("Task not found"), WORKING, FINISHED],
    )

    assert run.output["answer"] == "the result"
    assert run.output["state"] == "TASK_STATE_COMPLETED"
    assert slept == [1, 10]


async def test_a_run_that_does_not_wait_reports_the_task(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run(reportCompletion=False)

    await run_executor(
        module, port_client, run, A2A_ENGINE, send_body={"task": WORKING}
    )

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert completed["status_label"] == "Task running"
    assert "did not wait" in completed["message"]
    assert run.output["taskId"] == "t-1"


async def test_the_wait_ends_with_the_time_the_turn_was_given(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run()
    soon = asyncio.get_running_loop().time() + 0.05

    await run_executor(
        module,
        port_client,
        run,
        A2A_ENGINE,
        send=[(json.dumps({"task": WORKING}), soon)],
        task=WORKING,
    )

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert "stopped waiting" in completed["message"]


async def test_an_answer_is_repeated_until_the_task_is_found(
    module: Any, port_client: MagicMock, slept: list[float]
) -> None:
    run = make_node_run(taskId="t-1", contextId="ctx-1")
    lost = TaskNotFoundError("Task not found")

    send = await run_executor(
        module,
        port_client,
        run,
        A2A_ENGINE,
        send=[lost, lost, (json.dumps({"task": FINISHED}), 0.0)],
    )

    assert send.await_count == 3
    assert send.await_args is not None
    message = send.await_args.args[2]["message"]
    assert (message["taskId"], message["contextId"]) == ("t-1", "ctx-1")


async def test_a_new_prompt_is_sent_once(module: Any, port_client: MagicMock) -> None:
    send = AsyncMock(side_effect=TaskNotFoundError("Task not found"))
    with (
        patch("gcp_core.actions.abstract_executor.ocean") as mock_ocean,
        patch.object(
            module,
            "read_engine",
            AsyncMock(return_value=AgentRuntimeEngine.model_validate(A2A_ENGINE)),
        ),
        patch.object(module, "send_message", send),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(AgentRuntimeError):
            await module.TriggerAgentExecutor().execute(make_node_run())

    assert send.await_count == 1


async def test_a_session_is_continued_as_its_own_user_without_naming_them(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run(sessionId="s-1")

    send = await run_executor(
        module,
        port_client,
        run,
        ADK_ENGINE,
        session={"userId": "owner@corp.com"},
        send_body={"content": {"parts": [{"text": "hi"}]}},
    )

    assert send.await_args is not None
    assert send.await_args.args[2]["input"]["user_id"] == "owner@corp.com"
    message = port_client.report_run_completed.await_args.kwargs["message"]
    logs = [call.args[1] for call in port_client.post_run_log.await_args_list]
    assert "owner@corp.com" not in f"{run.output} {message} {logs}"


@pytest.mark.parametrize("blank", [None, ""])
@pytest.mark.parametrize(
    "field", ["sessionId", "userId", "contextId", "taskId", "classMethod", "apiMode"]
)
async def test_an_input_nobody_filled_in_reads_as_absent(
    module: Any, port_client: MagicMock, field: str, blank: str | None
) -> None:
    run = make_node_run(
        **{field: blank}, reportCompletion=None, includeConversation=None
    )

    await run_executor(
        module, port_client, run, UNARY_ENGINE, send_body={"output": "hi"}
    )

    assert run.output["answer"] == "hi"


async def test_an_adk_agent_that_publishes_nothing_is_still_reached(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run()

    send = await run_executor(
        module, port_client, run, {"spec": {"agentFramework": "google-adk"}}
    )

    assert send.await_args is not None
    assert send.await_args.args[1] == module.STREAM_QUERY_ENDPOINT
    assert send.await_args.args[2]["classMethod"] == "async_stream_query"


async def test_an_adk_stream_answers_with_what_the_model_said(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run()
    events = [
        {"invocation_id": "e", "content": {"parts": [{"text": "Checking."}]}},
        {
            "invocation_id": "e",
            "content": {
                "parts": [{"text": "hidden", "thought": True}, {"text": "Sunny."}]
            },
        },
        {"invocation_id": "e", "actions": {}},
    ]

    await run_executor(
        module,
        port_client,
        run,
        ADK_ENGINE,
        send_body="\n".join(json.dumps(event) for event in events),
    )

    assert run.output["answer"] == "Checking.\nSunny."


async def test_a_stream_that_ends_in_an_error_event_fails_the_run(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run()
    events = [
        {"invocation_id": "e", "content": {"parts": [{"text": "Checking."}]}},
        {"invocation_id": "e", "error_code": "SAFETY", "error_message": "blocked"},
    ]

    with pytest.raises(AgentTaskFailedError, match="blocked"):
        await run_executor(
            module,
            port_client,
            run,
            ADK_ENGINE,
            send_body="\n".join(json.dumps(event) for event in events),
        )

    assert run.output["sessionId"] == "opened-1"


async def test_a_method_that_takes_a_session_but_no_user_is_sent_no_user(
    module: Any, port_client: MagicMock
) -> None:
    engine = {"spec": {"classMethods": [method("chat", "", "message", "session_id")]}}
    run = make_node_run()

    send = await run_executor(module, port_client, run, engine)

    assert send.await_args.args[2]["input"] == {
        "message": "hello",
        "session_id": "opened-1",
    }
    assert "userId" not in run.output


async def test_an_error_inside_a_successful_a2a_send_is_not_an_answer(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run()

    with pytest.raises(AgentTaskFailedError, match="refused"):
        await run_executor(
            module,
            port_client,
            run,
            A2A_ENGINE,
            send_body={"error": {"message": "refused"}},
        )


@pytest.mark.parametrize("body", ["[1]", '"text"', "5", "null"])
@pytest.mark.parametrize("engine", [UNARY_ENGINE, A2A_ENGINE], ids=["query", "a2a"])
async def test_an_answer_that_is_not_an_object_is_reported_as_unreadable(
    module: Any, port_client: MagicMock, engine: Any, body: str
) -> None:
    with pytest.raises(AgentRuntimeError, match="unexpected response"):
        await run_executor(module, port_client, make_node_run(), engine, send_body=body)


async def test_the_closing_message_is_left_for_ocean_to_log(
    module: Any, port_client: MagicMock
) -> None:
    await run_executor(
        module, port_client, make_node_run(), UNARY_ENGINE, send_body={"output": "hi"}
    )

    closing = port_client.report_run_completed.await_args.kwargs["message"]
    logged = [call.args[1] for call in port_client.post_run_log.await_args_list]
    assert closing not in logged


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(http_error({"error": {"message": "x"}}, 500), id="server error"),
        pytest.param(AccessTokenError("no token"), id="no credential"),
        pytest.param(TaskNotFoundError("Task not found"), id="another copy answered"),
    ],
)
async def test_a_check_that_fails_does_not_end_the_wait(
    module: Any, port_client: MagicMock, slept: list[float], failure: Exception
) -> None:
    run = make_node_run()

    await run_executor(
        module,
        port_client,
        run,
        A2A_ENGINE,
        send_body={"task": WORKING},
        task=[failure, failure, WORKING, failure, failure, FINISHED],
    )

    assert run.output["answer"] == "the result"
    assert port_client.report_run_completed.await_args.kwargs["success"] is True


async def test_checks_that_keep_failing_report_the_task_not_a_failure(
    module: Any, port_client: MagicMock, slept: list[float]
) -> None:
    run = make_node_run()

    await run_executor(
        module,
        port_client,
        run,
        A2A_ENGINE,
        send_body={"task": WORKING},
        task=http_error({"error": {"message": "denied"}}, 403),
    )

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert completed["status_label"] == "Task running"
    assert "denied" in completed["message"]
    assert "get_agent_task" in completed["message"]
    assert run.output["taskId"] == "t-1"
    assert run.output["state"] == "TASK_STATE_WORKING"
    assert len(slept) == 2


async def test_a_task_never_found_is_reported_as_it_was_accepted(
    module: Any, port_client: MagicMock
) -> None:
    run = make_node_run()
    soon = asyncio.get_running_loop().time() + 0.05

    await run_executor(
        module,
        port_client,
        run,
        A2A_ENGINE,
        send=[(json.dumps({"task": WORKING}), soon)],
        task=TaskNotFoundError("Task not found"),
    )

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert "Task not found" in completed["message"]
    assert run.output["taskId"] == "t-1"


async def run_with_tokens(
    module: Any, port_client: MagicMock, run: Any, tokens: list[Any], **answers: Any
) -> None:
    with patch.object(module, "access_token", AsyncMock(side_effect=tokens)):
        await run_executor(module, port_client, run, **answers)


async def test_a_credential_lost_while_waiting_does_not_lose_the_task(
    module: Any, port_client: MagicMock, slept: list[float]
) -> None:
    run = make_node_run()

    await run_with_tokens(
        module,
        port_client,
        run,
        ["tok", AccessTokenError("503"), "tok"],
        engine=A2A_ENGINE,
        send_body={"task": WORKING},
        task=FINISHED,
    )

    assert run.output["answer"] == "the result"


@pytest.mark.parametrize("second, turns", [("new", 1), (AccessTokenError("503"), None)])
async def test_the_conversation_is_read_with_its_own_token(
    module: Any, port_client: MagicMock, second: Any, turns: int | None
) -> None:
    run = make_node_run(sessionId="s-1", includeConversation=True)
    read = AsyncMock(return_value=([MagicMock()], True))

    with patch.object(module, "read_conversation", read):
        await run_with_tokens(
            module,
            port_client,
            run,
            ["old", second],
            engine=UNARY_ENGINE,
            send_body={"output": "the answer"},
        )

    assert run.output["answer"] == "the answer"
    assert run.output.get("turnCount") == turns
    if turns:
        assert read.await_args is not None
        assert read.await_args.args[-1] == "new"


async def test_an_action_run_does_not_read_a_conversation_it_cannot_publish(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(
        agentRuntime=ENGINE, prompt="hi", sessionId="s-1", includeConversation=True
    )
    read = AsyncMock()

    with patch.object(module, "read_conversation", read):
        await run_executor(
            module, port_client, run, UNARY_ENGINE, send_body={"output": "hi"}
        )

    read.assert_not_awaited()


@pytest.mark.parametrize("field", ["agentRuntime", "sessionId", "taskId"])
def test_an_id_ending_in_a_line_break_is_refused(field: str) -> None:
    from gcp_core.actions.models import AgentTaskInputs, TriggerAgentInputs

    given = {"agentRuntime": ENGINE, "prompt": "hi"}
    inputs: Any = TriggerAgentInputs
    if field == "taskId":
        given, inputs = {"agentRuntime": ENGINE}, AgentTaskInputs
    value = ENGINE if field == "agentRuntime" else "id-1"

    with pytest.raises(InvalidActionParametersError):
        inputs.from_execution_properties(given | {field: f"{value}\n"})


async def test_an_agent_deleted_while_waiting_fails_the_run_at_once(
    module: Any, port_client: MagicMock, slept: list[float]
) -> None:
    run = make_node_run()

    with pytest.raises(AgentGoneError):
        await run_executor(
            module,
            port_client,
            run,
            A2A_ENGINE,
            send_body={"task": WORKING},
            task=AgentGoneError("The Reasoning Engine was not found"),
        )

    assert slept == []
    assert run.output["taskId"] == "t-1"


class Turns:
    """An executor whose turns end when the test says so."""

    def __init__(self, module: Any, port_client: MagicMock, engine: Any) -> None:
        self.executor = module.TriggerAgentExecutor()
        self.started: list[str] = []
        self.release = asyncio.Event()
        self.error: Exception | None = None
        self.port_client = port_client
        self.patches: list[Any] = [
            patch.object(module, "MAX_WAITING_RUNS", 2),
            patch.object(module, "access_token", AsyncMock(return_value="tok")),
            patch.object(
                module,
                "read_engine",
                AsyncMock(return_value=AgentRuntimeEngine.parse_obj(engine)),
            ),
            patch.object(self.executor, "_trigger_method", self.turn),
            patch.object(self.executor, "_trigger_a2a", self.turn),
            patch("gcp_core.actions.abstract_executor.ocean", self.ocean),
            patch.object(module, "ocean", self.ocean),
        ]

    @property
    def ocean(self) -> MagicMock:
        return MagicMock(port_client=self.port_client)

    async def turn(self, run: Any, *_: Any) -> None:
        self.started.append(run.id)
        await self.release.wait()
        if self.error:
            raise self.error

    async def run(self, run_id: str, **properties: Any) -> None:
        run = make_node_run(**properties)
        run.id = run_id
        async with asyncio.timeout(1):
            await self.executor.execute(run)

    def __enter__(self) -> "Turns":
        for each in self.patches:
            each.start()
        return self

    def __exit__(self, *_: Any) -> None:
        for each in self.patches:
            each.stop()


async def settle() -> None:
    for _ in range(10):
        await asyncio.sleep(0)


@pytest.mark.parametrize("engine", [ADK_ENGINE, A2A_ENGINE])
async def test_a_waiting_run_frees_the_worker(
    module: Any, port_client: MagicMock, on_the_worker: AsyncMock, engine: Any
) -> None:
    with Turns(module, port_client, engine) as turns:
        await turns.run("one")
        on_the_worker.assert_awaited_once()
        await settle()
        assert turns.started == ["one"]
        turns.release.set()
        await settle()
        assert not turns.executor._waiting


async def test_a_run_past_the_cap_waits_on_the_worker(
    module: Any, port_client: MagicMock
) -> None:
    with Turns(module, port_client, ADK_ENGINE) as turns:
        await turns.run("one")
        await turns.run("two")
        third = asyncio.create_task(turns.run("three"))
        await settle()
        assert not third.done()
        turns.release.set()
        await third
        await settle()


async def test_prompts_to_one_conversation_are_taken_in_turn(
    module: Any, port_client: MagicMock
) -> None:
    with Turns(module, port_client, ADK_ENGINE) as turns:
        await turns.run("one", sessionId="s-1")
        second = asyncio.create_task(turns.run("two", sessionId="s-1"))
        await settle()
        assert turns.started == ["one"]
        turns.release.set()
        await second
        await settle()
        assert turns.started == ["one", "two"]


@pytest.mark.parametrize(
    "error, message, label",
    [
        (AgentRuntimeError("refused"), "refused", "Trigger failed"),
        (AgentTaskFailedError("it failed"), "it failed", "Agent failed"),
        (RuntimeError("broke"), "Failed to execute run: broke", "Trigger failed"),
    ],
)
async def test_a_failure_after_the_worker_is_freed_fails_the_run(
    module: Any, port_client: MagicMock, error: Exception, message: str, label: str
) -> None:
    with Turns(module, port_client, ADK_ENGINE) as turns:
        turns.error = error
        await turns.run("one")
        turns.release.set()
        await settle()

    port_client.report_run_completed.assert_awaited_once()
    reported = port_client.report_run_completed.await_args.kwargs
    assert reported == {"success": False, "message": message, "status_label": label}
