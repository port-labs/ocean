from loguru import logger
from pydantic import ValidationError
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun

from gcp_core.actions.abstract_executor import AbstractGCPExecutor
from gcp_core.actions.agent_runtime import cancel_task
from gcp_core.actions.exceptions import (
    TRANSPORT_FAILURES,
    AgentRuntimeError,
    request_failed,
)
from gcp_core.actions.models import AgentTask, AgentTaskInputs
from gcp_core.actions.utils import access_token

CANCELLING_STATUS_LABEL = "Cancelling task"
CANCELLED_STATUS_LABEL = "Task cancelled"
UNENDED_STATUS_LABEL = "Still running"


class CancelAgentTaskExecutor(AbstractGCPExecutor):
    """Stop a task an earlier send started on an agent reached over A2A.

    The agent decides: one that has already ended is refused with the state it reached.
    """

    ACTION_NAME = "cancel_agent_task"

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        task_id = run.execution_properties.get("taskId")
        return task_id if isinstance(task_id, str) else None

    async def execute(self, run: IntegrationRun) -> None:
        inputs = AgentTaskInputs.from_execution_properties(run.execution_properties)
        name = inputs.agentRuntime

        await ocean.port_client.post_run_log(
            run,
            f"Cancelling task {inputs.taskId} on agent runtime {name}",
            status_label=CANCELLING_STATUS_LABEL,
            should_raise=False,
        )

        token = await access_token()

        try:
            cancelled = await cancel_task(name, inputs.taskId, token)
        except TRANSPORT_FAILURES as error:
            raise request_failed(
                error,
                f"cancel task {inputs.taskId} on agent runtime '{name}'",
                "whether it stopped is unknown. Read the task before cancelling it again",
            ) from error

        try:
            task = AgentTask.model_validate(cancelled)
        except ValidationError as error:
            raise AgentRuntimeError(
                f"Agent runtime '{name}' cancelled task {inputs.taskId} and described it in a "
                f"shape this action cannot read: {error}"
            ) from error

        state = task.state
        said = task.said()
        logger.info(f"Task {inputs.taskId} on agent runtime {name} now reads {state}")

        if state is None:
            raise AgentRuntimeError(
                f"Agent runtime '{name}' took the cancel of task {inputs.taskId} and answered "
                f"without a state, so whether it stopped cannot be reported."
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

        # The agent answers a cancel it accepted with the task, so a state that has not ended says
        # the cancel was taken and the work was not stopped.
        ended = task.failed()
        message = (
            f"Task {inputs.taskId} on {name} was cancelled"
            if ended
            else f"Task {inputs.taskId} on {name} took the cancel and still reads {state}"
        )

        await ocean.port_client.report_run_completed(
            run,
            success=True,
            message=message + (f": {said}" if said else ""),
            status_label=CANCELLED_STATUS_LABEL if ended else UNENDED_STATUS_LABEL,
        )
