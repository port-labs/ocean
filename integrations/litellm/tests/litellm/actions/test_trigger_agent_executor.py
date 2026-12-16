from typing import Any
from unittest.mock import MagicMock

import httpx
import pytest
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

from litellm.actions.trigger_agent_executor import TriggerAgentExecutor, read_reply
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
    assert call.args == ("v1/a2a/agent%2F1/message/send",)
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

    await executor.execute(make_run("trigger_agent", {"agentId": "a", "prompt": "p"}))

    call = port_client.report_run_completed.await_args
    assert call.args[1] is True
    assert "the task is working" in call.args[2]
    assert call.kwargs["status_label"] == "Task running"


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
    request = httpx.Request("POST", "http://litellm.test/v1/a2a/nope/message/send")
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

    with pytest.raises(LitellmActionError, match="OCEAN__CLIENT_TIMEOUT"):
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


def test_read_reply_unwraps_a2a_1_0_results() -> None:
    wrapped = {"message": {"contextId": "c", "parts": [{"text": "hi"}]}}
    assert read_reply(wrapped) == ("hi", "c", None, "completed")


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
    assert call.args == ("v1/a2a/a/message/send",)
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

    assert client.send_api_request.await_args.args == ("v1/a2a/agent-1/message/send",)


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

    with pytest.raises(LitellmActionError, match='returned an error: {"code": -32603}'):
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
