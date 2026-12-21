from collections.abc import Iterator
from typing import Any
from unittest.mock import MagicMock, patch

import httpx
import pytest
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

from litellm.actions.a2a import A2AMessage, A2ATask, JsonRpcResponse
from litellm.actions.trigger_agent_executor import TriggerAgentExecutor
from litellm.helpers.exceptions import LitellmActionError
from tests.litellm.actions.conftest import make_action_run, make_run


def _message(text: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": "run-1",
        "result": {
            "kind": "message",
            "role": "agent",
            "contextId": "ctx-1",
            "parts": [{"kind": "text", "text": text}],
        },
    }


def _task(state: str, text: str = "") -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": "run-1",
        "result": {
            "kind": "task",
            "id": "task-1",
            "contextId": "ctx-1",
            "status": {"state": state},
            "artifacts": [{"parts": [{"kind": "text", "text": text}]}] if text else [],
        },
    }


@pytest.fixture
def executor() -> TriggerAgentExecutor:
    return TriggerAgentExecutor()


class _Clock:
    """Stands in for time.monotonic and asyncio.sleep: sleeping moves time on."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture(autouse=True)
def clock() -> Iterator[_Clock]:
    fake = _Clock()
    module = "litellm.actions.trigger_agent_executor"
    with (
        patch(f"{module}.time.monotonic", fake.monotonic),
        patch(f"{module}.asyncio.sleep", fake.sleep),
    ):
        yield fake


async def test_sends_message_and_reports_the_reply(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.return_value = _message("All systems green")
    run = make_run(
        "trigger_agent",
        {"agentId": "agent/1", "prompt": "status?", "contextId": "ctx-1"},
    )

    await executor.execute(run)

    call = client.send_api_request.await_args
    assert call.args == ("a2a/agent%2F1",)
    body = call.kwargs["json_data"]
    assert body["method"] == "message/send"
    assert body["id"] == "run-1"
    assert body["params"]["message"]["parts"] == [{"kind": "text", "text": "status?"}]
    assert body["params"]["message"]["contextId"] == "ctx-1"
    assert run.output["reply"] == "All systems green"
    assert run.output["contextId"] == "ctx-1"
    port_client.report_run_completed.assert_awaited_once_with(
        run,
        True,
        "LiteLLM agent agent/1 replied (contextId ctx-1): All systems green",
        status_label="Agent replied",
    )


async def test_new_conversation_sends_no_context_id(
    executor: TriggerAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.return_value = _message("hi")

    await executor.execute(
        make_action_run("trigger_agent", {"agentId": "a", "prompt": "hello"})
    )

    message = client.send_api_request.await_args.kwargs["json_data"]["params"][
        "message"
    ]
    assert "contextId" not in message


async def test_completed_task_succeeds(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.return_value = _task("TASK_STATE_COMPLETED", "done")

    await executor.execute(make_run("trigger_agent", {"agentId": "a", "prompt": "p"}))

    message = port_client.report_run_completed.await_args.args[2]
    assert message == "LiteLLM agent a replied (contextId ctx-1, taskId task-1): done"


async def test_failed_task_fails_the_run(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.return_value = _task("failed", "tool crashed")

    with pytest.raises(LitellmActionError, match="ended the task as failed") as error:
        await executor.execute(
            make_run("trigger_agent", {"agentId": "a", "prompt": "p"})
        )

    assert "tool crashed" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


async def test_unfinished_task_completes_with_its_state(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.return_value = _task("working")
    run = make_run("trigger_agent", {"agentId": "a", "prompt": "p"})

    await executor.execute(run)

    # Without reportCompletion the message is sent non-blocking and the task
    # is not checked again.
    calls = _rpc_calls(client)
    assert [method for method, _, _ in calls] == ["message/send"]
    assert calls[0][1]["configuration"] == {"blocking": False}
    call = port_client.report_run_completed.await_args
    assert call.args[1] is True
    assert call.args[2] == (
        "The task of LiteLLM agent a is working (contextId ctx-1, taskId task-1). "
        "reportCompletion is false, so the run did not wait for it to end. "
        "Run get_task with this agentId and taskId to check it."
    )
    assert call.kwargs["status_label"] == "Task running"
    assert run.output["taskId"] == "task-1"
    assert run.output["state"] == "working"


async def test_report_completion_sends_a_blocking_message(
    executor: TriggerAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.return_value = _message("hi")

    await executor.execute(
        make_run(
            "trigger_agent",
            {"agentId": "a", "prompt": "p", "reportCompletion": True},
        )
    )

    params = client.send_api_request.await_args.kwargs["json_data"]["params"]
    assert "configuration" not in params


async def test_report_completion_without_task_id_says_it_cannot_check(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    response = _task("working")
    del response["result"]["id"]
    client.send_api_request.return_value = response

    await executor.execute(
        make_run(
            "trigger_agent",
            {"agentId": "a", "prompt": "p", "reportCompletion": True},
        )
    )

    assert client.send_api_request.await_count == 1
    message = port_client.report_run_completed.await_args.args[2]
    assert message.endswith("The agent sent no taskId, so the run cannot check it.")


async def test_agent_server_error_fails_the_run(
    executor: TriggerAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.return_value = {
        "jsonrpc": "2.0",
        "id": "run-1",
        "error": {"code": -32601, "message": "Method not found"},
    }

    with pytest.raises(LitellmActionError, match="returned an error: Method not found"):
        await executor.execute(
            make_run("trigger_agent", {"agentId": "a", "prompt": "p"})
        )


async def test_unknown_agent_reports_the_proxy_reason(
    executor: TriggerAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    request = httpx.Request("POST", "http://litellm.test/a2a/nope")
    response = httpx.Response(
        404,
        json={
            "jsonrpc": "2.0",
            "error": {"code": -32000, "message": "Agent 'nope' not found"},
        },
        request=request,
    )
    client.send_api_request.side_effect = httpx.HTTPStatusError(
        "404", request=request, response=response
    )

    with pytest.raises(LitellmActionError) as error:
        await executor.execute(
            make_run("trigger_agent", {"agentId": "nope", "prompt": "p"})
        )

    assert str(error.value).endswith("HTTP 404: Agent 'nope' not found")


async def test_timeout_explains_how_to_wait_longer(
    executor: TriggerAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.side_effect = httpx.ReadTimeout("slow")

    with pytest.raises(LitellmActionError, match="Raise timeoutSeconds"):
        await executor.execute(
            make_run("trigger_agent", {"agentId": "a", "prompt": "p"})
        )


@pytest.mark.parametrize("response", [[], {"jsonrpc": "2.0", "id": "1"}])
async def test_malformed_response_fails(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    ocean_mocks: MagicMock,
    response: object,
) -> None:
    client.send_api_request.return_value = response

    with pytest.raises(LitellmActionError):
        await executor.execute(
            make_run("trigger_agent", {"agentId": "a", "prompt": "p"})
        )


@pytest.mark.parametrize("missing", ["agentId", "prompt"])
async def test_missing_input_is_rejected(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    ocean_mocks: MagicMock,
    missing: str,
) -> None:
    properties = {"agentId": "a", "prompt": "p"}
    del properties[missing]

    with pytest.raises(InvalidActionParametersError, match=missing):
        await executor.execute(make_run("trigger_agent", properties))

    client.send_api_request.assert_not_awaited()


async def test_partition_key_follows_the_conversation(
    executor: TriggerAgentExecutor,
) -> None:
    run = make_run("trigger_agent", {"agentId": "a", "prompt": "p", "contextId": "c"})
    assert await executor._get_partition_key(run) == "c"
    assert (
        await executor._get_partition_key(make_run("trigger_agent", {"agentId": "a"}))
        is None
    )


def test_a2a_1_0_results_are_unwrapped() -> None:
    wrapped = {"message": {"contextId": "c", "parts": [{"text": "hi"}]}}
    reply = JsonRpcResponse.model_validate({"result": wrapped}).result
    assert isinstance(reply, A2AMessage)
    assert (reply.text, reply.contextId, reply.task_id, reply.state) == (
        "hi",
        "c",
        None,
        "completed",
    )


def test_a2a_1_0_task_states_are_normalized() -> None:
    task = {"task": {"id": "t", "status": {"state": "TASK_STATE_INPUT_REQUIRED"}}}
    reply = JsonRpcResponse.model_validate({"result": task}).result
    assert isinstance(reply, A2ATask)
    assert reply.state == "input-required"


async def test_long_reply_is_capped_everywhere_port_stores_it(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    reply = "x" * 60_000
    client.send_api_request.return_value = _message(reply)
    run = make_run("trigger_agent", {"agentId": "a", "prompt": "p"})

    await executor.execute(run)

    log = port_client.post_run_log.await_args_list[-1].args[1]
    message = port_client.report_run_completed.await_args.args[2]
    assert "[reply cut at 10000 of 60000 characters]" in log
    assert len(log) < 10_100
    assert "[reply cut at 2000 of 60000 characters]" in message
    assert run.output["reply"].endswith("[reply cut at 50000 of 60000 characters]")


async def test_inputs_are_trimmed(
    executor: TriggerAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.return_value = _message("hi")
    run = make_run(
        "trigger_agent", {"agentId": " a ", "prompt": " hello ", "contextId": " c "}
    )

    await executor.execute(run)

    call = client.send_api_request.await_args
    assert call.args == ("a2a/a",)
    message = call.kwargs["json_data"]["params"]["message"]
    assert message["parts"] == [{"kind": "text", "text": "hello"}]
    assert message["contextId"] == "c"
    assert await executor._get_partition_key(run) == "c"


@pytest.mark.parametrize("blank", ["", "   "])
async def test_blank_prompt_is_rejected(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    ocean_mocks: MagicMock,
    blank: str,
) -> None:
    with pytest.raises(InvalidActionParametersError, match="prompt"):
        await executor.execute(
            make_run("trigger_agent", {"agentId": "a", "prompt": blank})
        )

    client.send_api_request.assert_not_awaited()


async def test_agent_entity_from_a_workflow_input_is_accepted(
    executor: TriggerAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.return_value = _message("hi")
    entity = {"identifier": "agent-1", "title": "Helpdesk", "properties": {}}

    await executor.execute(
        make_run("trigger_agent", {"agentId": entity, "prompt": "hello"})
    )

    assert client.send_api_request.await_args.args == ("a2a/agent-1",)


async def test_missing_agent_id_names_the_workflow_expression(
    executor: TriggerAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    with pytest.raises(
        InvalidActionParametersError, match="agentId: no value was sent"
    ):
        await executor.execute(
            make_run("trigger_agent", {"agentId": None, "prompt": "hello"})
        )

    client.send_api_request.assert_not_awaited()


async def test_task_waiting_for_input_says_how_to_answer_it(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.return_value = _task("input-required", "Which region?")
    run = make_run("trigger_agent", {"agentId": "a", "prompt": "p"})

    await executor.execute(run)

    call = port_client.report_run_completed.await_args
    assert call.args[1] is True
    assert "needs more input" in call.args[2]
    assert "(contextId ctx-1, taskId task-1)" in call.args[2]
    assert "Which region?" in call.args[2]
    assert call.kwargs["status_label"] == "Input required"
    assert run.output["taskId"] == "task-1"
    assert run.output["state"] == "input-required"


async def test_task_id_answers_the_waiting_task(
    executor: TriggerAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.return_value = _task("completed", "eu-west-1 it is")

    await executor.execute(
        make_run(
            "trigger_agent",
            {
                "agentId": "a",
                "prompt": "eu-west-1",
                "contextId": "ctx-1",
                "taskId": " task-1 ",
            },
        )
    )

    message = client.send_api_request.await_args.kwargs["json_data"]["params"][
        "message"
    ]
    assert message["contextId"] == "ctx-1"
    assert message["taskId"] == "task-1"


async def test_agent_error_without_a_message_shows_the_error(
    executor: TriggerAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.return_value = {
        "jsonrpc": "2.0",
        "id": "run-1",
        "error": {"code": -32603},
    }

    with pytest.raises(
        LitellmActionError, match="returned an error: JSON-RPC error -32603"
    ):
        await executor.execute(
            make_run("trigger_agent", {"agentId": "a", "prompt": "p"})
        )


async def test_reply_without_context_id_names_no_ids(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.return_value = {
        "jsonrpc": "2.0",
        "id": "run-1",
        "result": {"kind": "message", "parts": [{"kind": "text", "text": "ok"}]},
    }

    await executor.execute(make_run("trigger_agent", {"agentId": "a", "prompt": "p"}))

    assert port_client.report_run_completed.await_args.args[2] == (
        "LiteLLM agent a replied: ok"
    )


def _rpc_calls(client: MagicMock) -> list[tuple[str, dict[str, Any], float]]:
    return [
        (
            call.kwargs["json_data"]["method"],
            call.kwargs["json_data"]["params"],
            call.kwargs["timeout"],
        )
        for call in client.send_api_request.await_args_list
    ]


async def test_working_task_is_checked_until_it_completes(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
    clock: _Clock,
) -> None:
    client.send_api_request.side_effect = [
        _task("working"),
        _task("working"),
        _task("completed", "Report ready"),
    ]
    run = make_run(
        "trigger_agent",
        {
            "agentId": "a",
            "prompt": "p",
            "timeoutSeconds": 120,
            "reportCompletion": True,
        },
    )

    await executor.execute(run)

    calls = _rpc_calls(client)
    assert [method for method, _, _ in calls] == [
        "message/send",
        "tasks/get",
        "tasks/get",
    ]
    assert calls[0][2] == 120
    assert calls[1][1] == {"id": "task-1"}
    # Each check only waits for the time that is left.
    assert calls[1][2] == 110
    assert calls[2][2] == 100
    assert clock.sleeps == [10, 10]
    assert run.output["state"] == "completed"
    assert run.output["reply"] == "Report ready"
    assert port_client.report_run_completed.await_args.kwargs == {
        "status_label": "Agent replied"
    }


async def test_working_task_stops_being_checked_at_the_timeout(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
    clock: _Clock,
) -> None:
    client.send_api_request.return_value = _task("working")

    await executor.execute(
        make_run(
            "trigger_agent",
            {
                "agentId": "a",
                "prompt": "p",
                "timeoutSeconds": 25,
                "reportCompletion": True,
            },
        )
    )

    assert sum(clock.sleeps) == 25
    assert [method for method, _, _ in _rpc_calls(client)] == [
        "message/send",
        "tasks/get",
        "tasks/get",
    ]
    message = port_client.report_run_completed.await_args.args[2]
    assert "still working after 25 seconds" in message
    assert port_client.report_run_completed.await_args.kwargs == {
        "status_label": "Task running"
    }


async def test_agent_without_tasks_get_reports_the_running_task(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.side_effect = [
        _task("working"),
        {
            "jsonrpc": "2.0",
            "id": "run-1-1",
            "error": {"code": -32601, "message": "Method not found: tasks/get"},
        },
    ]
    run = make_run(
        "trigger_agent", {"agentId": "a", "prompt": "p", "reportCompletion": True}
    )

    await executor.execute(run)

    call = port_client.report_run_completed.await_args
    assert call.args[1] is True
    assert "could not be checked" in call.args[2]
    assert "Method not found: tasks/get" in call.args[2]
    assert call.kwargs == {"status_label": "Task running"}
    assert run.output["state"] == "working"


async def test_default_timeout_is_sent_with_the_message(
    executor: TriggerAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.return_value = _message("hi")

    await executor.execute(
        make_run(
            "trigger_agent", {"agentId": "a", "prompt": "p", "timeoutSeconds": None}
        )
    )

    assert client.send_api_request.await_args.kwargs["timeout"] == 600


@pytest.mark.parametrize("seconds", [0, 6001])
async def test_timeout_outside_the_proxy_limit_is_rejected(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    ocean_mocks: MagicMock,
    seconds: int,
) -> None:
    with pytest.raises(InvalidActionParametersError, match="timeoutSeconds"):
        await executor.execute(
            make_run(
                "trigger_agent",
                {"agentId": "a", "prompt": "p", "timeoutSeconds": seconds},
            )
        )

    client.send_api_request.assert_not_awaited()


async def test_fractional_timeout_is_accepted(
    executor: TriggerAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.return_value = _message("hi")

    await executor.execute(
        make_run(
            "trigger_agent", {"agentId": "a", "prompt": "p", "timeoutSeconds": 30.5}
        )
    )

    assert client.send_api_request.await_args.kwargs["timeout"] == 30.5


async def test_task_id_without_context_id_is_rejected(
    executor: TriggerAgentExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    with pytest.raises(InvalidActionParametersError, match="contextId"):
        await executor.execute(
            make_run("trigger_agent", {"agentId": "a", "prompt": "p", "taskId": "t"})
        )

    client.send_api_request.assert_not_awaited()


async def test_task_that_fails_while_checked_fails_the_run(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.side_effect = [
        _task("working", "Gathering the data"),
        _task("failed"),
    ]
    run = make_run(
        "trigger_agent", {"agentId": "a", "prompt": "p", "reportCompletion": True}
    )

    with pytest.raises(LitellmActionError) as error:
        await executor.execute(run)

    assert "ended the task as failed" in str(error.value)
    # The progress text from before the failure is not shown as its reason.
    assert "Gathering the data" not in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


async def test_waiting_task_without_context_id_does_not_say_how_to_answer(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    reply = _task("input-required", "Which region?")
    del reply["result"]["contextId"]
    client.send_api_request.return_value = reply

    await executor.execute(make_run("trigger_agent", {"agentId": "a", "prompt": "p"}))

    message = port_client.report_run_completed.await_args.args[2]
    assert "needs more input" in message
    assert "Run trigger_agent again" not in message
