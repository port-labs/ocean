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

from gcp_core.actions.exceptions import AgentRuntimeError

ACTION = "cancel_agent_task"
ENGINE = (
    "projects/308151239094/locations/us-central1/reasoningEngines/8161465630894063616"
)
TASK = "2755f08e-d26f-428c-8bde-dacde4f33933"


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
    import gcp_core.actions.cancel_agent_task_executor

    return gcp_core.actions.cancel_agent_task_executor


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


# What the live cancel answered on ocean-a2a-slow: the task, with the state it reached.
CANCELLED = {
    "id": TASK,
    "contextId": "e9e74865-9174-458f-8782-8cda7bdd3994",
    "status": {"state": "TASK_STATE_CANCELLED"},
    "history": [{"role": "ROLE_USER", "content": [{"text": "cancel probe"}]}],
}


def http_error(body: Any, status_code: int) -> AgentRuntimeError:
    """What `agent_runtime` raises once it has turned a refusal into this action's own error."""
    response = httpx.Response(
        status_code, json=body, request=httpx.Request("POST", "https://x")
    )
    return AgentRuntimeError.from_response(
        response, f"Could not cancel task {TASK} on agent runtime '{ENGINE}'"
    )


async def run_executor(
    module: Any, port_client: MagicMock, run: Any, outcome: Any
) -> MagicMock:
    cancel = (
        AsyncMock(side_effect=outcome)
        if isinstance(outcome, Exception)
        else AsyncMock(return_value=outcome)
    )
    with (
        patch.object(module, "ocean") as mock_ocean,
        patch("gcp_core.actions.abstract_executor.ocean", mock_ocean),
        patch.object(module, "cancel_task", cancel),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        await module.CancelAgentTaskExecutor().execute(run)
    return cancel


async def test_a_cancel_is_reported_as_made(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, taskId=TASK)

    cancel = await run_executor(module, port_client, run, CANCELLED)

    assert cancel.await_args is not None
    assert cancel.await_args.args[1] == TASK
    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert completed["status_label"] == "Cancel sent"
    assert completed["message"].startswith(f"Sent a cancel for task {TASK} on {ENGINE}")
    port_client.post_run_log.assert_awaited_with(
        run, completed["message"], should_raise=False
    )


async def test_a_task_that_already_ended_carries_the_agent_s_own_refusal(
    module: Any, port_client: MagicMock
) -> None:
    """A cancel the agent refuses names the state it reached, which is the only way a caller learns
    why. Measured: HTTP 409 on a task that had already failed."""
    run = make_run(agentRuntime=ENGINE, taskId=TASK)
    refusal = http_error(
        {
            "error": {
                "code": 409,
                "message": (
                    "Reasoning Engine Execution failed.\nError Details: "
                    '{"message":"Task cannot be canceled - current state: TaskState.failed"}'
                ),
                "status": "ABORTED",
            }
        },
        status_code=409,
    )

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(module, port_client, run, refusal)

    assert "Task cannot be canceled" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


async def test_a_task_the_instance_never_saw_is_reported_as_the_agent_put_it(
    module: Any, port_client: MagicMock
) -> None:
    """An agent keeping its tasks in memory serves several instances behind one address, so a
    cancel can reach one that never saw the send. Measured on ocean-a2a-slow."""
    run = make_run(agentRuntime=ENGINE, taskId=TASK)
    missing = http_error(
        {
            "error": {
                "code": 404,
                "message": 'Error Details: {"message":"Task not found"}',
                "status": "NOT_FOUND",
            }
        },
        status_code=404,
    )

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(module, port_client, run, missing)

    assert "Task not found" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.ConnectError("no route"), id="no route"),
        pytest.param(httpx.ReadTimeout("no answer"), id="read timed out"),
        pytest.param(httpx.RemoteProtocolError("server hung up"), id="hung up"),
        pytest.param(json.JSONDecodeError("not json", "doc", 0), id="non-JSON"),
        pytest.param(TimeoutError("waited too long"), id="outlasted its bound"),
    ],
)
async def test_a_transport_failure_propagates_unchanged(
    module: Any, port_client: MagicMock, failure: Exception
) -> None:
    run = make_run(agentRuntime=ENGINE, taskId=TASK)

    with pytest.raises(type(failure)):
        await run_executor(module, port_client, run, failure)

    port_client.report_run_completed.assert_not_awaited()


async def test_the_task_is_published_for_a_later_step(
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
                "taskId": TASK,
            },
        ),
    )

    await run_executor(module, port_client, run, CANCELLED)

    assert run.output == {
        "agentRuntime": ENGINE,
        "taskId": TASK,
        "state": "TASK_STATE_CANCELLED",
        "contextId": "e9e74865-9174-458f-8782-8cda7bdd3994",
    }


async def test_what_the_agent_said_about_the_task_is_published_as_the_answer(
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
                "taskId": TASK,
            },
        ),
    )

    await run_executor(
        module,
        port_client,
        run,
        {
            "id": TASK,
            "status": {
                "state": "TASK_STATE_CANCELLED",
                "message": {"parts": [{"text": "stopped on request"}]},
            },
        },
    )

    assert run.output["answer"] == "stopped on request"


async def test_a_cancel_in_an_unreadable_shape_is_reported_not_raised_raw(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, taskId=TASK)

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(
            module, port_client, run, {"status": {"state": ["not", "a", "string"]}}
        )

    assert "cannot read" in str(error.value)


@pytest.mark.parametrize(
    "properties",
    [
        pytest.param({"taskId": TASK}, id="no agentRuntime"),
        pytest.param({"agentRuntime": ENGINE}, id="no taskId"),
        pytest.param(
            {"agentRuntime": ENGINE, "taskId": "../../tasks/other"},
            id="a task id with a path",
        ),
    ],
)
async def test_invalid_inputs_fail_before_any_call(
    module: Any, port_client: MagicMock, properties: dict[str, Any]
) -> None:
    run = make_run(**properties)
    cancel = AsyncMock()

    with (
        patch.object(module, "ocean") as mock_ocean,
        patch("gcp_core.actions.abstract_executor.ocean", mock_ocean),
        patch.object(module, "cancel_task", cancel),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(InvalidActionParametersError):
            await module.CancelAgentTaskExecutor().execute(run)

    cancel.assert_not_awaited()


async def test_two_cancels_of_one_task_are_queued_behind_each_other(
    module: Any, port_client: MagicMock
) -> None:
    """A second cancel is refused with the state the first produced, so the two must not race."""
    executor = module.CancelAgentTaskExecutor()
    run = make_run(agentRuntime=ENGINE, taskId=TASK)

    assert await executor._get_partition_key(run) == TASK
    assert await executor._get_partition_key(make_run(agentRuntime=ENGINE)) is None


@pytest.mark.parametrize(
    "task, state",
    [
        pytest.param({"id": TASK, "status": {}}, None, id="no state"),
        pytest.param(
            {"id": TASK, "status": {"state": "TASK_STATE_WORKING"}},
            "TASK_STATE_WORKING",
            id="still working",
        ),
        pytest.param(
            {"id": TASK, "status": {"state": "TASK_STATE_FAILED"}},
            "TASK_STATE_FAILED",
            id="already failed",
        ),
        pytest.param(
            {"id": TASK, "status": {"state": "TASK_STATE_CANCELED"}},
            "TASK_STATE_CANCELED",
            id="one l",
        ),
    ],
)
async def test_the_cancel_reports_the_same_act_whatever_state_comes_back(
    module: Any, port_client: MagicMock, task: dict[str, Any], state: str | None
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
                "taskId": TASK,
            },
        ),
    )

    await run_executor(module, port_client, run, task)

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert completed["message"] == f"Sent a cancel for task {TASK} on {ENGINE}"
    assert completed["status_label"] == "Cancel sent"
    assert run.output.get("state") == state
