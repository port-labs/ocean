import json

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun

from gcp_core.actions.abstract_executor import AbstractGCPExecutor
from gcp_core.actions.agent_runtime import create_session
from gcp_core.actions.exceptions import AgentRuntimeError
from gcp_core.actions.models import CreateAgentSessionInputs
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
            # Nothing was created: the API refuses the whole session, by field name.
            raise AgentRuntimeError.from_response(
                error.response, f"Could not open a session on agent runtime '{name}'"
            ) from error
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as error:
            # No connection was established, so nothing was created.
            raise AgentRuntimeError(
                f"Could not reach agent runtime '{name}' to open a session: {error}"
            ) from error
        except (httpx.ReadTimeout, httpx.ReadError, TimeoutError) as error:
            # The create was written, or an operation was already running, so it may have been
            # accepted. Saying it was not created would send the caller to retry an id that is
            # taken.
            raise AgentRuntimeError(
                f"Opening a session on agent runtime '{name}' did not finish in time, so whether "
                f"it exists is unknown. Check before retrying with the same id: {error}"
            ) from error
        except (httpx.HTTPError, json.JSONDecodeError) as error:
            raise AgentRuntimeError(
                f"Could not open a session on agent runtime '{name}': {error}"
            ) from error

        session_id = str(session.get("name", "")).rsplit("/", 1)[-1]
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
