from typing import Any
from unittest.mock import MagicMock

import httpx
import pytest
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

from litellm.actions.get_task_executor import GetTaskExecutor
from litellm.helpers.exceptions import LitellmActionError
from tests.litellm.actions.conftest import make_action_run, make_run


def _task(state: str, text: str = "", task_id: str | None = "task-1") -> dict[str, Any]:
    result: dict[str, Any] = {
        "kind": "task",
        "contextId": "ctx-1",
        "status": {"state": state},
        "artifacts": [{"parts": [{"kind": "text", "text": text}]}] if text else [],
    }
    if task_id:
        result["id"] = task_id
    return {"jsonrpc": "2.0", "id": "run-1", "result": result}


@pytest.fixture
def executor() -> GetTaskExecutor:
    return GetTaskExecutor()


async def test_completed_task_reports_the_reply(
    executor: GetTaskExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.return_value = _task("completed", "Report ready")
    run = make_run("get_task", {"agentId": "agent/1", "taskId": " task-1 "})

    await executor.execute(run)

    call = client.send_api_request.await_args
    assert call.args == ("a2a/agent%2F1",)
    assert call.kwargs["method"] == "POST"
    assert call.kwargs["json_data"] == {
        "jsonrpc": "2.0",
        "id": "run-1",
        "method": "tasks/get",
        "params": {"id": "task-1"},
    }
    assert run.output == {
        "agentId": "agent/1",
        "contextId": "ctx-1",
        "taskId": "task-1",
        "state": "completed",
        "reply": "Report ready",
    }
    port_client.report_run_completed.assert_awaited_once_with(
        run,
        True,
        "LiteLLM agent agent/1 replied (contextId ctx-1, taskId task-1): "
        "Report ready",
        status_label="Agent replied",
    )


async def test_running_task_succeeds_with_its_state(
    executor: GetTaskExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.return_value = _task("TASK_STATE_WORKING")
    run = make_run("get_task", {"agentId": "a", "taskId": "task-1"})

    await executor.execute(run)

    assert run.output["state"] == "working"
    call = port_client.report_run_completed.await_args
    assert call.args[1] is True
    assert call.args[2] == (
        "The task of LiteLLM agent a is working (contextId ctx-1, taskId task-1). "
        "Run get_task again later to check it."
    )
    assert call.kwargs == {"status_label": "Task running"}


async def test_failed_task_fails_the_run(
    executor: GetTaskExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.return_value = _task("failed", "tool crashed")

    with pytest.raises(LitellmActionError, match="ended the task as failed"):
        await executor.execute(
            make_action_run("get_task", {"agentId": "a", "taskId": "task-1"})
        )

    port_client.report_run_completed.assert_not_awaited()


async def test_task_waiting_for_input_says_how_to_answer_it(
    executor: GetTaskExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.return_value = _task("input-required", "Which env?")

    await executor.execute(make_run("get_task", {"agentId": "a", "taskId": "task-1"}))

    call = port_client.report_run_completed.await_args
    assert "Which env?" in call.args[2]
    assert "Run trigger_agent again with this contextId and taskId" in call.args[2]
    assert call.kwargs == {"status_label": "Input required"}


async def test_task_without_an_id_keeps_the_requested_one(
    executor: GetTaskExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.return_value = _task("working", task_id=None)
    run = make_run("get_task", {"agentId": "a", "taskId": "task-9"})

    await executor.execute(run)

    assert run.output["taskId"] == "task-9"


async def test_unknown_task_fails_with_the_agent_error(
    executor: GetTaskExecutor,
    client: MagicMock,
    port_client: MagicMock,
    ocean_mocks: MagicMock,
) -> None:
    client.send_api_request.return_value = {
        "jsonrpc": "2.0",
        "id": "run-1",
        "error": {"code": -32001, "message": "Task not found"},
    }

    with pytest.raises(LitellmActionError, match="Task not found") as error:
        await executor.execute(
            make_run("get_task", {"agentId": "a", "taskId": "missing"})
        )

    assert error.value.status_label == "Agent failed"
    port_client.report_run_completed.assert_not_awaited()


async def test_unknown_agent_reports_the_proxy_reason(
    executor: GetTaskExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    request = httpx.Request("POST", "http://proxy/a2a/nope")
    response = httpx.Response(
        404, request=request, json={"error": {"message": "Agent 'nope' not found"}}
    )
    client.send_api_request.side_effect = httpx.HTTPStatusError(
        "404", request=request, response=response
    )

    with pytest.raises(
        LitellmActionError, match="Could not check the task of"
    ) as error:
        await executor.execute(
            make_run("get_task", {"agentId": "nope", "taskId": "task-1"})
        )

    assert "Agent 'nope' not found" in str(error.value)
    assert error.value.status_label == "Check failed"


async def test_timeout_fails_the_run(
    executor: GetTaskExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.side_effect = httpx.ReadTimeout("slow")

    with pytest.raises(LitellmActionError, match="did not return task task-1"):
        await executor.execute(
            make_run("get_task", {"agentId": "a", "taskId": "task-1"})
        )


@pytest.mark.parametrize("missing", ["agentId", "taskId"])
async def test_missing_input_is_rejected(
    executor: GetTaskExecutor,
    client: MagicMock,
    ocean_mocks: MagicMock,
    missing: str,
) -> None:
    properties = {"agentId": "a", "taskId": "task-1"}
    del properties[missing]

    with pytest.raises(InvalidActionParametersError, match=missing):
        await executor.execute(make_run("get_task", properties))

    client.send_api_request.assert_not_awaited()


async def test_agent_entity_from_a_workflow_input_is_accepted(
    executor: GetTaskExecutor, client: MagicMock, ocean_mocks: MagicMock
) -> None:
    client.send_api_request.return_value = _task("completed", "ok")

    await executor.execute(
        make_run("get_task", {"agentId": {"identifier": "agent-1"}, "taskId": "t"})
    )

    assert client.send_api_request.await_args.args == ("a2a/agent-1",)
