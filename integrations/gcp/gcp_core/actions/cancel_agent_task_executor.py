from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun

from gcp_core.actions.abstract_executor import AbstractGCPExecutor
from gcp_core.actions.agent_runtime import (
    A2A_POST_QUOTA,
    cancel_task,
    read_engine,
    until_found,
)
from gcp_core.actions.models import (
    CANCELLED_TASK_STATES,
    MAX_REPLY_IN_MESSAGE,
    MAX_REPLY_IN_OUTPUT,
    AgentTaskInputs,
    cap,
)
from gcp_core.actions.utils import access_token

CANCELLING_STATUS_LABEL = "Cancelling task"
CANCELLED_STATUS_LABEL = "Task cancelled"
CANCEL_SENT_STATUS_LABEL = "Cancel sent"


class CancelAgentTaskExecutor(AbstractGCPExecutor):
    """Stop a task on an agent reached over A2A."""

    ACTION_NAME = "cancel_agent_task"
    FAILED_STATUS_LABEL = "Cancel failed"
    QUOTAS = (A2A_POST_QUOTA,)

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        task_id = run.execution_properties.get("taskId")
        return task_id if isinstance(task_id, str) else None

    async def _execute(self, run: IntegrationRun) -> None:
        inputs = AgentTaskInputs.from_execution_properties(run.execution_properties)
        name = inputs.agentRuntime

        await ocean.port_client.post_run_log(
            run,
            f"Cancelling task {inputs.taskId} on agent runtime {name}",
            status_label=CANCELLING_STATUS_LABEL,
            should_raise=False,
        )

        token = await access_token()

        a2a = (await read_engine(name, token)).a2a
        reply = await until_found(lambda: cancel_task(name, inputs.taskId, token, a2a))

        cancelled = reply.state in CANCELLED_TASK_STATES
        await self._complete(
            run,
            message=("Cancelled" if cancelled else "Sent a cancel for")
            + f" task {inputs.taskId} on agent runtime {name}"
            + (f": {cap(reply.text, MAX_REPLY_IN_MESSAGE)}" if reply.text else ""),
            status_label=(
                CANCELLED_STATUS_LABEL if cancelled else CANCEL_SENT_STATUS_LABEL
            ),
            output={
                key: value
                for key, value in (
                    ("agentRuntime", name),
                    ("taskId", inputs.taskId),
                    ("state", reply.state),
                    ("contextId", reply.contextId),
                    ("answer", cap(reply.text, MAX_REPLY_IN_OUTPUT)),
                )
                if value
            },
        )
