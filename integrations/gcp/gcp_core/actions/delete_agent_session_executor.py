from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun

from gcp_core.actions.abstract_executor import AbstractGCPExecutor
from gcp_core.actions.agent_runtime import delete_session
from gcp_core.actions.models import DeleteAgentSessionInputs
from gcp_core.actions.utils import access_token

CLOSING_STATUS_LABEL = "Closing session"
CLOSED_STATUS_LABEL = "Session closed"


class DeleteAgentSessionExecutor(AbstractGCPExecutor):
    """Close a session and delete everything said in it."""

    ACTION_NAME = "delete_agent_session"
    FAILED_STATUS_LABEL = "Close failed"

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        session_id = run.execution_properties.get("sessionId")
        return session_id if isinstance(session_id, str) else None

    async def _execute(self, run: IntegrationRun) -> None:
        inputs = DeleteAgentSessionInputs.from_execution_properties(
            run.execution_properties
        )
        name = inputs.agentRuntime

        await ocean.port_client.post_run_log(
            run,
            f"Closing session {inputs.sessionId} on agent runtime {name}",
            status_label=CLOSING_STATUS_LABEL,
            should_raise=False,
        )

        token = await access_token()

        await delete_session(name, inputs.sessionId, token)

        logger.info(f"Closed session {inputs.sessionId} on agent runtime {name}")

        await self._complete(
            run,
            message=f"Closed session {inputs.sessionId} on agent runtime {name}",
            status_label=CLOSED_STATUS_LABEL,
            output={"agentRuntime": name, "sessionId": inputs.sessionId},
        )
