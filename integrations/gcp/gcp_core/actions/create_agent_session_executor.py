import json

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun

from gcp_core.actions.abstract_executor import AbstractGCPExecutor
from gcp_core.actions.agent_runtime import create_session, patch_session
from gcp_core.actions.exceptions import AgentRuntimeError
from gcp_core.actions.models import CreateAgentSessionInputs
from gcp_core.actions.utils import access_token

SESSION_CREATE_METHOD = "create_session"

OPENING_STATUS_LABEL = "Opening session"
OPENED_STATUS_LABEL = "Session opened"


class CreateAgentSessionExecutor(AbstractGCPExecutor):
    """Open a conversation an agent can be messaged in more than once.

    Without this a message opens a session the engine names itself, which nothing afterwards can
    address, so a conversation could only ever be one turn long.
    """

    ACTION_NAME = "create_agent_session"

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        # Two runs naming one session would otherwise race to create it.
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
            session = await create_session(
                name,
                SESSION_CREATE_METHOD,
                inputs.userId,
                inputs.sessionId,
                inputs.state,
                token,
            )
        except httpx.HTTPStatusError as error:
            raise AgentRuntimeError.from_response(
                error.response, f"Could not open a session on agent runtime '{name}'"
            ) from error
        except (httpx.HTTPError, json.JSONDecodeError) as error:
            raise AgentRuntimeError(
                f"Could not open a session on agent runtime '{name}': {error}"
            ) from error

        session_id = session.get("id")
        if not session_id:
            raise AgentRuntimeError(
                f"Agent runtime '{name}' answered '{SESSION_CREATE_METHOD}' with no session id"
            )

        expires = None
        metadata = inputs.metadata()
        if metadata:
            # One patch, on a session just created: a patch that leaves labels out of its mask
            # empties them, so there is never a second.
            try:
                patched = await patch_session(name, str(session_id), metadata, token)
            except httpx.HTTPStatusError as error:
                raise AgentRuntimeError.from_response(
                    error.response,
                    f"Opened session {session_id} on agent runtime '{name}' but could not set "
                    "what it carries",
                ) from error
            # ValueError is the session-id guard: this is the one call given an id the engine
            # chose rather than one an input model already checked, so its refusal is reported
            # like any other instead of reaching Port as a stack trace.
            except (httpx.HTTPError, json.JSONDecodeError, ValueError) as error:
                raise AgentRuntimeError(
                    f"Opened session {session_id} on agent runtime '{name}' but could not set "
                    f"what it carries: {error}"
                ) from error
            expires = patched.get("expireTime")

        logger.info(f"Opened session {session_id} on agent runtime {name}")

        if isinstance(run, WorkflowNodeRun):
            run.output = {
                key: value
                for key, value in (
                    ("agentRuntime", name),
                    ("sessionId", str(session_id)),
                    ("userId", inputs.userId),
                    ("expireTime", expires),
                )
                if value
            }

        summary = (
            f"Opened session {session_id} on {name} for {inputs.userId}. Pass both to "
            "send_agent_message to hold a conversation in it."
        )
        if expires:
            summary = f"{summary} It expires at {expires}."

        await ocean.port_client.report_run_completed(
            run,
            success=True,
            message=summary,
            status_label=OPENED_STATUS_LABEL,
        )
