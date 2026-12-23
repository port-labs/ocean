from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun

from gcp_core.actions.abstract_executor import AbstractGCPExecutor
from gcp_core.actions.models import CreateAgentSessionInputs
from gcp_core.actions.sessions import open_session
from gcp_core.actions.utils import access_token

OPENING_STATUS_LABEL = "Opening session"
OPENED_STATUS_LABEL = "Session opened"


class CreateAgentSessionExecutor(AbstractGCPExecutor):
    """Open a conversation an agent can be messaged in more than once.

    Without it a message opens a session the engine names itself, which nothing can address.
    """

    ACTION_NAME = "create_agent_session"

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        session_id = run.execution_properties.get("sessionId")
        return session_id if isinstance(session_id, str) else None

    async def execute(self, run: IntegrationRun) -> None:
        inputs = CreateAgentSessionInputs.from_execution_properties(
            run.execution_properties
        )
        name = inputs.agentRuntime

        await ocean.port_client.post_run_log(
            run,
            f"Opening a session on agent runtime {name} for {inputs.userId}",
            status_label=OPENING_STATUS_LABEL,
            should_raise=False,
        )

        token = await access_token()

        session_id = await open_session(
            name,
            inputs.sessionId,
            inputs.body(),
            token,
            "whether it exists is unknown. Check before retrying with the same id",
        )

        if isinstance(run, WorkflowNodeRun):
            run.output = {
                "agentRuntime": name,
                "sessionId": session_id,
                "userId": inputs.userId,
            }

        summary = (
            f"Opened session {session_id} on {name} for {inputs.userId}. Pass both to "
            "send_agent_message to hold a conversation in it."
        )

        await ocean.port_client.report_run_completed(
            run,
            success=True,
            message=summary,
            status_label=OPENED_STATUS_LABEL,
        )
