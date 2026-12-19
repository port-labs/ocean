import json
from typing import Any

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun

from gcp_core.actions.abstract_executor import AbstractGCPExecutor
from gcp_core.actions.agent_runtime import read_task
from gcp_core.actions.exceptions import AgentTaskFailedError, AgentRuntimeError
from gcp_core.actions.models import GetAgentTaskInputs
from gcp_core.actions.utils import MAX_AGENT_TEXT_CHARS, access_token

# Google classifies completed, failed, cancelled and rejected as ending a task, and input- and
# auth-required as the agent waiting on a person.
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


def _task_text(task: dict[str, Any]) -> str:
    """Whatever the agent said about the task, which is where a failure explains itself. Optional:
    every reading carries a state, only some carry a message."""
    content = task.get("status", {}).get("message", {}).get("content", [])
    texts = [part["text"] for part in content if isinstance(part.get("text"), str)]
    joined = " ".join(texts)
    return joined[:MAX_AGENT_TEXT_CHARS] if joined else ""


class GetAgentTaskExecutor(AbstractGCPExecutor):
    """Read back a task an earlier send started, without a run holding a worker while the agent
    works.

    A task that ended badly fails the run; one still in progress succeeds with its state, so a
    workflow can come back to it.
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
            task = await read_task(name, inputs.taskId, token, inputs.historyLength)
        except httpx.HTTPStatusError as error:
            raise AgentRuntimeError.from_response(
                error.response,
                f"Could not read task {inputs.taskId} on agent runtime '{name}'",
            ) from error
        except (httpx.HTTPError, json.JSONDecodeError) as error:
            raise AgentRuntimeError(
                f"Could not read task {inputs.taskId} on agent runtime '{name}': {error}"
            ) from error

        state = task.get("status", {}).get("state")
        said = _task_text(task)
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
                    ("contextId", task.get("contextId")),
                )
                if value
            }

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
