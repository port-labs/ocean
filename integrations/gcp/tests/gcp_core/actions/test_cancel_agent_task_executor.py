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
from gcp_core.actions.models import A2A_1_0, AgentReply, AgentRuntimeEngine

ACTION = "cancel_agent_task"
ENGINE = (
    "projects/308151239094/locations/us-central1/reasoningEngines/8161465630894063616"
)
TASK = "2755f08e-d26f-428c-8bde-dacde4f33933"

AGENT = AgentRuntimeEngine.model_validate(
    {
        "spec": {
            "agentCard": {
                "supportedInterfaces": [
                    {"protocolBinding": "HTTP+JSON", "protocolVersion": "1.0"}
                ]
            }
        }
    }
)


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


CANCELLED = {
    "id": TASK,
    "contextId": "e9e74865-9174-458f-8782-8cda7bdd3994",
    "status": {"state": "TASK_STATE_CANCELLED"},
    "history": [{"role": "ROLE_USER", "content": [{"text": "cancel probe"}]}],
}


def http_error(body: Any, status_code: int) -> AgentRuntimeError:
    """What `agent_runtime` raises for a refusal."""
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
        else AsyncMock(return_value=AgentReply.from_task(outcome))
    )
    with (
        patch.object(module, "ocean") as mock_ocean,
        patch("gcp_core.actions.abstract_executor.ocean", mock_ocean),
        patch.object(module, "read_engine", AsyncMock(return_value=AGENT)),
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
    assert cancel.await_args.args[3] is A2A_1_0
    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert completed["status_label"] == "Task cancelled"
    assert completed["message"].startswith(
        f"Cancelled task {TASK} on agent runtime {ENGINE}"
    )


async def test_a_task_that_already_ended_carries_the_agent_s_own_refusal(
    module: Any, port_client: MagicMock
) -> None:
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

    with pytest.raises(AgentRuntimeError) as error:
        await run_executor(module, port_client, run, refusal)

    assert "Task cannot be canceled" in str(error.value)
    assert error.value.status_label == "Cancel failed"
    port_client.report_run_completed.assert_not_awaited()


async def test_a_task_the_instance_never_saw_is_reported_as_the_agent_put_it(
    module: Any, port_client: MagicMock
) -> None:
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

    with pytest.raises(AgentRuntimeError) as error:
        await run_executor(module, port_client, run, missing)

    assert "Task not found" in str(error.value)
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
        patch.object(module, "read_engine", AsyncMock(return_value=AGENT)),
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
    executor = module.CancelAgentTaskExecutor()
    run = make_run(agentRuntime=ENGINE, taskId=TASK)

    assert await executor._get_partition_key(run) == TASK
    assert await executor._get_partition_key(make_run(agentRuntime=ENGINE)) is None


@pytest.mark.parametrize(
    "task, state, cancelled",
    [
        pytest.param({"id": TASK, "status": {}}, None, False, id="no state"),
        pytest.param(
            {"id": TASK, "status": {"state": "TASK_STATE_WORKING"}},
            "TASK_STATE_WORKING",
            False,
            id="still working",
        ),
        pytest.param(
            {"id": TASK, "status": {"state": "TASK_STATE_FAILED"}},
            "TASK_STATE_FAILED",
            False,
            id="already failed",
        ),
        pytest.param(
            {"id": TASK, "status": {"state": "TASK_STATE_CANCELED"}},
            "TASK_STATE_CANCELED",
            True,
            id="one l",
        ),
    ],
)
async def test_a_task_is_only_called_cancelled_when_the_agent_says_so(
    module: Any,
    port_client: MagicMock,
    task: dict[str, Any],
    state: str | None,
    cancelled: bool,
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
    done = "Cancelled" if cancelled else "Sent a cancel for"
    assert completed["message"] == f"{done} task {TASK} on agent runtime {ENGINE}"
    assert completed["status_label"] == (
        "Task cancelled" if cancelled else "Cancel sent"
    )
    assert run.output.get("state") == state
