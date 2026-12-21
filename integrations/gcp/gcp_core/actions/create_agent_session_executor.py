import json

import httpx
from loguru import logger
from pydantic import ValidationError
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun

from gcp_core.actions.abstract_executor import AbstractGCPExecutor
from gcp_core.actions.agent_runtime import create_session
from gcp_core.actions.exceptions import NEVER_SENT, AgentRuntimeError
from gcp_core.actions.models import AgentSession, CreateAgentSessionInputs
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

        try:
            session = await create_session(name, inputs.sessionId, inputs.body(), token)
        except httpx.HTTPStatusError as error:
            raise AgentRuntimeError.from_response(
                error.response, f"Could not open a session on agent runtime '{name}'"
            ) from error
        except NEVER_SENT as error:
            raise AgentRuntimeError(
                f"Could not reach agent runtime '{name}' to open a session: {error}"
            ) from error
        except (httpx.HTTPError, TimeoutError, json.JSONDecodeError) as error:
            # Everything left here was sent. An undecodable or non-JSON body arrives only after the
            # status passed, so the session is likelier to exist than not, and a retry would hit an
            # id that is taken.
            raise AgentRuntimeError(
                f"Opening a session on agent runtime '{name}' was not seen through, so whether it "
                f"exists is unknown. Check before retrying with the same id: {error}"
            ) from error

        try:
            session_id = AgentSession.model_validate(session).session_id
        except ValidationError as error:
            raise AgentRuntimeError(
                f"Agent runtime '{name}' opened a session and described it in a shape this "
                f"action cannot read: {error}"
            ) from error
        if not session_id:
            raise AgentRuntimeError(
                f"Agent runtime '{name}' opened a session but named no id for it"
            )

        logger.info(f"Opened session {session_id} on agent runtime {name}")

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
