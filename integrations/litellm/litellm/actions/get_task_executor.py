import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.models import IntegrationRun

from litellm.actions.a2a import AbstractA2AExecutor, JsonRpcRequest, TaskQueryParams
from litellm.actions.utils import EntityId, NonEmptyStr
from litellm.helpers.exceptions import LitellmActionError

CHECKING_STATUS_LABEL = "Checking task"
CHECK_FAILED_STATUS_LABEL = "Check failed"

# tasks/get only reads the task, so the agent server should answer quickly.
GET_TASK_TIMEOUT_SECONDS = 60


class GetTaskInputs(AbstractActionInput):
    agentId: EntityId
    taskId: NonEmptyStr


class GetTaskExecutor(AbstractA2AExecutor):
    """Read an A2A task's state and reply with `tasks/get` through the proxy.

    It is how a workflow comes back to a task that trigger_agent started
    without waiting. The run reports the task the same way trigger_agent
    does: a failed task fails the run, and a task still in progress succeeds
    with its state so the workflow can check again later.
    """

    ACTION_NAME = "get_task"

    async def execute(self, run: IntegrationRun) -> None:
        inputs = GetTaskInputs.from_execution_properties(run.execution_properties)

        await ocean.port_client.post_run_log(
            run,
            f"Checking task {inputs.taskId} of LiteLLM agent {inputs.agentId}",
            status_label=CHECKING_STATUS_LABEL,
            should_raise=False,
        )
        try:
            reply = await self._call(
                inputs.agentId,
                JsonRpcRequest(
                    id=run.id,
                    method="tasks/get",
                    params=TaskQueryParams(id=inputs.taskId),
                ),
                GET_TASK_TIMEOUT_SECONDS,
                "check the task of",
                CHECK_FAILED_STATUS_LABEL,
            )
        except httpx.TimeoutException:
            raise LitellmActionError(
                f"LiteLLM agent {inputs.agentId} did not return task "
                f"{inputs.taskId} within {GET_TASK_TIMEOUT_SECONDS} seconds.",
                status_label=CHECK_FAILED_STATUS_LABEL,
            )
        logger.info(
            "LiteLLM agent {} task {} is {}",
            inputs.agentId,
            inputs.taskId,
            reply.state,
        )
        await self._report(
            run,
            inputs.agentId,
            reply,
            "Run get_task again later to check it.",
            # Some agent servers leave the id out of the task they return.
            task_id=inputs.taskId,
        )
