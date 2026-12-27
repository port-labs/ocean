from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun

from gcp_core.actions.abstract_executor import AbstractGCPExecutor
from gcp_core.actions.agent_runtime import read_engine, read_task, until_found
from gcp_core.actions.models import AgentTaskInputs
from gcp_core.actions.utils import access_token

CHECKING_STATUS_LABEL = "Checking task"


class GetAgentTaskExecutor(AbstractGCPExecutor):
    """Check a task on an agent reached over A2A and report its answer."""

    ACTION_NAME = "get_agent_task"
    FAILED_STATUS_LABEL = "Check failed"

    async def _execute(self, run: IntegrationRun) -> None:
        inputs = AgentTaskInputs.from_execution_properties(run.execution_properties)
        name = inputs.agentRuntime

        await ocean.port_client.post_run_log(
            run,
            f"Checking task {inputs.taskId} on agent runtime {name}",
            status_label=CHECKING_STATUS_LABEL,
            should_raise=False,
        )

        token = await access_token()

        a2a = (await read_engine(name, token)).a2a
        reply = await until_found(lambda: read_task(name, inputs.taskId, token, a2a))

        logger.info(f"Task {inputs.taskId} on agent runtime {name} reads {reply.state}")
        await self._report_reply(
            run,
            reply,
            {"agentRuntime": name, "taskId": inputs.taskId},
            unfinished="Run get_agent_task again to check it later.",
        )
