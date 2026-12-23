import httpx
from pydantic import ValidationError
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun

from gcp_core.actions.abstract_executor import AbstractGCPExecutor
from gcp_core.actions.agent_runtime import cancel_task
from gcp_core.actions.exceptions import AgentRuntimeError
from gcp_core.actions.models import AgentTask, AgentTaskInputs
from gcp_core.actions.utils import access_token

CANCELLING_STATUS_LABEL = "Cancelling task"
CANCELLED_STATUS_LABEL = "Cancel sent"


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
        except httpx.HTTPStatusError as error:
            raise AgentRuntimeError.from_response(
                error.response,
                f"Could not cancel task {inputs.taskId} on agent runtime '{name}'",
            )

        try:
            task = AgentTask.model_validate(cancelled)
        except ValidationError as error:
            raise AgentRuntimeError(
                f"Agent runtime '{name}' answered the cancel of task {inputs.taskId} in a shape "
                f"this action cannot read: {error}"
            ) from error

        await self._complete(
            run,
            message=f"Sent a cancel for task {inputs.taskId} on {name}"
            + (f", which now reads {task.state}" if task.state else ""),
            status_label=CANCELLED_STATUS_LABEL,
            output={
                key: value
                for key, value in (
                    ("agentRuntime", name),
                    ("taskId", inputs.taskId),
                    ("state", task.state),
                    ("contextId", task.contextId),
                    ("answer", task.said()),
                )
                if value
            },
        )
