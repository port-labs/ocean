import httpx
from loguru import logger
from pydantic import ValidationError
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun

from gcp_core.actions.abstract_executor import AbstractGCPExecutor
from gcp_core.actions.agent_runtime import read_task
from gcp_core.actions.exceptions import AgentRuntimeError, AgentTaskFailedError
from gcp_core.actions.models import AgentTask, AgentTaskInputs
from gcp_core.actions.utils import access_token

CHECKING_STATUS_LABEL = "Checking task"
READ_STATUS_LABEL = "Task read"


class GetAgentTaskExecutor(AbstractGCPExecutor):
    """Read back a task an earlier send started, without a run waiting on it.

    A task that ended badly fails the run; one still in progress succeeds with its state.
    """

    ACTION_NAME = "get_agent_task"

    async def execute(self, run: IntegrationRun) -> None:
        inputs = AgentTaskInputs.from_execution_properties(run.execution_properties)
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
            )

        said = task.said()
        logger.info(f"Task {inputs.taskId} on agent runtime {name} reads {task.state}")

        if task.failed():
            raise AgentTaskFailedError(
                f"Task {inputs.taskId} on agent runtime '{name}' ended as {task.state}"
                + (f": {said}" if said else "")
            )

        await self._complete(
            run,
            message=f"Task {inputs.taskId} on {name}"
            + (f" reads {task.state}" if task.state else " answered with no state")
            + (f": {said}" if said else ""),
            status_label=READ_STATUS_LABEL,
            output={
                key: value
                for key, value in (
                    ("agentRuntime", name),
                    ("taskId", inputs.taskId),
                    ("state", task.state),
                    ("contextId", task.contextId),
                    ("answer", said),
                )
                if value
            },
        )
