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

ACTION = "get_agent_task"
ENGINE = "projects/308151239094/locations/us-east1/reasoningEngines/5956784563383435264"
TASK = "230c2aad-93bc-4dea-b595-cbb9ef4d3385"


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
    import gcp_core.actions.get_agent_task_executor

    return gcp_core.actions.get_agent_task_executor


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


def task_body(state: str, text: str | None = None) -> dict[str, Any]:
    """A task as the A2A read answers it: the state lives under `status`, and the top level
    carries no state of its own."""
    status: dict[str, Any] = {"state": state}
    if text is not None:
        status["message"] = {"role": "ROLE_AGENT", "content": [{"text": text}]}
    return {"id": TASK, "contextId": "ctx-1", "status": status}


async def run_executor(
    module: Any, port_client: MagicMock, run: Any, task: Any
) -> MagicMock:
    read = (
        AsyncMock(side_effect=task)
        if isinstance(task, Exception)
        else AsyncMock(return_value=task)
    )
    with (
        patch.object(module, "ocean") as mock_ocean,
        patch.object(module, "read_task", read),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        await module.GetAgentTaskExecutor().execute(run)
    return read


async def test_a_finished_task_reports_what_the_agent_said(
    module: Any, port_client: MagicMock
) -> None:
    run = make_run(agentRuntime=ENGINE, taskId=TASK)

    await run_executor(
        module, port_client, run, task_body("TASK_STATE_COMPLETED", "all done")
    )

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert completed["status_label"] == "Agent finished"
    assert "all done" in completed["message"]


@pytest.mark.parametrize(
    "state",
    ["TASK_STATE_FAILED", "TASK_STATE_CANCELED", "TASK_STATE_REJECTED"],
)
async def test_a_task_that_ended_badly_fails_the_run(
    module: Any, port_client: MagicMock, state: str
) -> None:
    """A workflow branching on this needs the failure to read as one."""
    run = make_run(agentRuntime=ENGINE, taskId=TASK)

    with pytest.raises(module.AgentTaskFailedError) as error:
        await run_executor(module, port_client, run, task_body(state, "why it stopped"))

    assert state in str(error.value)
    assert "why it stopped" in str(error.value)
    port_client.report_run_completed.assert_not_awaited()


@pytest.mark.parametrize("state", ["TASK_STATE_SUBMITTED", "TASK_STATE_WORKING"])
async def test_a_task_still_running_succeeds_with_its_state(
    module: Any, port_client: MagicMock, state: str
) -> None:
    """Checking on an unfinished task is not a failure, so the workflow can check again."""
    run = make_run(agentRuntime=ENGINE, taskId=TASK)

    await run_executor(module, port_client, run, task_body(state))

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert completed["status_label"] == "Agent working"
    assert state in completed["message"]


@pytest.mark.parametrize(
    "state", ["TASK_STATE_INPUT_REQUIRED", "TASK_STATE_AUTH_REQUIRED"]
)
async def test_a_task_waiting_on_a_person_says_so(
    module: Any, port_client: MagicMock, state: str
) -> None:
    run = make_run(agentRuntime=ENGINE, taskId=TASK)

    await run_executor(module, port_client, run, task_body(state))

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["success"] is True
    assert completed["status_label"] == "Input required"


async def test_an_unrecognised_state_is_not_read_as_finished(
    module: Any, port_client: MagicMock
) -> None:
    """A state this does not know must not pass for success, nor be called a failure."""
    run = make_run(agentRuntime=ENGINE, taskId=TASK)

    await run_executor(module, port_client, run, task_body("STATE_UNSPECIFIED"))

    completed = port_client.report_run_completed.await_args.kwargs
    assert completed["status_label"] == "Agent working"


async def test_the_state_is_read_from_status_not_the_top_level(
    module: Any, port_client: MagicMock
) -> None:
    """The task carries its state under `status`; the bare `state` spelling belongs to a
    different schema and does not appear on this read."""
    run = make_run(agentRuntime=ENGINE, taskId=TASK)
    body = task_body("TASK_STATE_COMPLETED")
    body["state"] = "FAILED"

    await run_executor(module, port_client, run, body)

    # Reading the top-level spelling instead would report this task as unfinished.
    assert port_client.report_run_completed.await_args.kwargs["status_label"] == (
        "Agent finished"
    )


async def test_the_history_length_is_passed_through(
    module: Any, port_client: MagicMock
) -> None:
    """Unset returns the whole conversation, which its own description says."""
    run = make_run(agentRuntime=ENGINE, taskId=TASK, historyLength=5)

    read = await run_executor(module, port_client, run, task_body("TASK_STATE_WORKING"))

    assert read.await_args.args[3] == 5


async def test_the_task_is_published_for_a_later_step(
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
                "taskId": TASK,
            },
        ),
    )

    await run_executor(module, port_client, run, task_body("TASK_STATE_WORKING"))

    assert run.output == {
        "agentRuntime": ENGINE,
        "taskId": TASK,
        "state": "TASK_STATE_WORKING",
        "contextId": "ctx-1",
    }


@pytest.mark.parametrize(
    "properties",
    [
        pytest.param({"taskId": TASK}, id="no agentRuntime"),
        pytest.param({"agentRuntime": ENGINE}, id="no taskId"),
        pytest.param(
            {"agentRuntime": ENGINE, "taskId": "../../tasks/x"},
            id="a task id with a path",
        ),
        pytest.param(
            {"agentRuntime": "not-a-name", "taskId": TASK}, id="not a resource name"
        ),
        pytest.param(
            {"agentRuntime": ENGINE, "taskId": TASK, "historyLength": -1},
            id="a negative history length",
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
        patch.object(module, "read_task", read),
        patch(
            "gcp_core.actions.utils.cloud_platform_token.get",
            AsyncMock(return_value="tok"),
        ),
    ):
        mock_ocean.port_client = port_client
        with pytest.raises(InvalidActionParametersError):
            await module.GetAgentTaskExecutor().execute(run)

    read.assert_not_awaited()


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(httpx.ConnectError("no route"), id="unreachable"),
        pytest.param(
            httpx.HTTPStatusError(
                "gone",
                request=httpx.Request("GET", "https://x"),
                response=httpx.Response(
                    404,
                    json={"error": {"message": "no such task"}},
                    request=httpx.Request("GET", "https://x"),
                ),
            ),
            id="no such task",
        ),
    ],
)
async def test_a_failed_read_is_reported_not_raised_raw(
    module: Any, port_client: MagicMock, failure: Exception
) -> None:
    run = make_run(agentRuntime=ENGINE, taskId=TASK)

    with pytest.raises(module.AgentRuntimeError):
        await run_executor(module, port_client, run, failure)


async def test_a_failed_read_is_not_labelled_a_failed_send(
    module: Any, port_client: MagicMock
) -> None:
    """The label reaches Port as it stands, and this action sends nothing."""
    run = make_run(agentRuntime=ENGINE, taskId=TASK)

    with pytest.raises(module.AgentRuntimeError) as error:
        await run_executor(module, port_client, run, httpx.ConnectError("no route"))

    assert error.value.status_label == "Request failed"


@pytest.mark.parametrize("value", [5, 5.0])
async def test_a_whole_number_history_length_is_taken_as_a_count(
    module: Any, port_client: MagicMock, value: Any
) -> None:
    """It reaches the API as a count in the query string, and Port types it as `number`."""
    run = make_run(agentRuntime=ENGINE, taskId=TASK, historyLength=value)

    read = await run_executor(module, port_client, run, task_body("TASK_STATE_WORKING"))

    assert read.await_args.args[3] == 5
    assert isinstance(read.await_args.args[3], int)


async def test_a_fractional_history_length_is_refused(
    module: Any, port_client: MagicMock
) -> None:
    """Half a turn is not a count, so it fails as an input rather than reaching the query."""
    run = make_run(agentRuntime=ENGINE, taskId=TASK, historyLength=2.5)

    with pytest.raises(InvalidActionParametersError):
        await run_executor(module, port_client, run, task_body("TASK_STATE_WORKING"))
