import json

import httpx
from loguru import logger
from pydantic import ValidationError
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun

from gcp_core.actions.abstract_executor import AbstractGCPExecutor
from gcp_core.actions.agent_runtime import read_task
from gcp_core.actions.exceptions import AgentTaskFailedError, AgentRuntimeError
from gcp_core.actions.models import AgentTask, GetAgentTaskInputs
from gcp_core.actions.utils import access_token

# Completed, failed, cancelled and rejected end a task; the other two wait on a person.
TASK_STATE_COMPLETED = "TASK_STATE_COMPLETED"
FAILED_TASK_STATES = frozenset(
    {"TASK_STATE_FAILED", "TASK_STATE_CANCELED", "TASK_STATE_REJECTED"}
)
INTERRUPTED_TASK_STATES = frozenset(
    {"TASK_STATE_INPUT_REQUIRED", "TASK_STATE_AUTH_REQUIRED"}
)

CHECKING_STATUS_LABEL = "Checking task"
COMPLETED_STATUS_LABEL = "Agent finished"
WORKING_STATUS_LABEL = "Agent working"
INPUT_REQUIRED_STATUS_LABEL = "Input required"


class GetAgentTaskExecutor(AbstractGCPExecutor):
    """Read back a task an earlier send started, without a run waiting on it.

    A task that ended badly fails the run; one still in progress succeeds with its state.
    """

    ACTION_NAME = "get_agent_task"

    async def execute(self, run: IntegrationRun) -> None:
        inputs = GetAgentTaskInputs.from_execution_properties(run.execution_properties)
        name = inputs.agentRuntime

        await ocean.port_client.post_run_log(
            run,
            f"Checking task {inputs.taskId} on agent runtime {name}",
            status_label=CHECKING_STATUS_LABEL,
            should_raise=False,
        )

        token = await access_token()

        try:
            task = AgentTask.model_validate(await read_task(name, inputs.taskId, token))
        except ValidationError as error:
            raise AgentRuntimeError(
                f"Agent runtime '{name}' answered task {inputs.taskId} with a shape this action "
                f"cannot read: {error}"
            ) from error
        except httpx.HTTPStatusError as error:
            raise AgentRuntimeError.from_response(
                error.response,
                f"Could not read task {inputs.taskId} on agent runtime '{name}'",
            ) from error
        except (httpx.HTTPError, json.JSONDecodeError) as error:
            raise AgentRuntimeError(
                f"Could not read task {inputs.taskId} on agent runtime '{name}': {error}"
            ) from error

        state = task.state
        said = task.said()
        logger.info(f"Task {inputs.taskId} on agent runtime {name} reads {state}")

        if state in FAILED_TASK_STATES:
            raise AgentTaskFailedError(
                f"Task {inputs.taskId} on agent runtime '{name}' ended as {state}"
                + (f": {said}" if said else "")
            )

        if isinstance(run, WorkflowNodeRun):
            run.output = {
                key: value
                for key, value in (
                    ("agentRuntime", name),
                    ("taskId", inputs.taskId),
                    ("state", state),
                    ("contextId", task.contextId),
                )
                if value
            }

        if state is None:
            raise AgentRuntimeError(
                f"Agent runtime '{name}' answered task {inputs.taskId} without a state, so where "
                f"it got to cannot be reported."
            )

        if state == TASK_STATE_COMPLETED:
            label = COMPLETED_STATUS_LABEL
            message = f"Task {inputs.taskId} on {name} completed"
        elif state in INTERRUPTED_TASK_STATES:
            label = INPUT_REQUIRED_STATUS_LABEL
            message = f"Task {inputs.taskId} on {name} is waiting on a person ({state})"
        else:
            label = WORKING_STATUS_LABEL
            message = (
                f"Task {inputs.taskId} on {name} has not finished ({state}). Check it "
                "again to see where it got to."
            )

        await ocean.port_client.report_run_completed(
            run,
            success=True,
            message=message + (f": {said}" if said else ""),
            status_label=label,
        )
