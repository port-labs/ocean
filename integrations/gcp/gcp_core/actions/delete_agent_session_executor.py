import json

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun

from gcp_core.actions.abstract_executor import AbstractGCPExecutor
from gcp_core.actions.agent_runtime import delete_session
from gcp_core.actions.exceptions import AgentRuntimeError
from gcp_core.actions.models import DeleteAgentSessionInputs
from gcp_core.actions.utils import access_token

SESSION_DELETE_METHOD = "delete_session"

CLOSING_STATUS_LABEL = "Closing session"
CLOSED_STATUS_LABEL = "Session closed"


class DeleteAgentSessionExecutor(AbstractGCPExecutor):
    """Drop a conversation and everything said in it.

    Only sessions a workflow opened: nothing ever learns the id of one the engine named itself.
    """

    ACTION_NAME = "delete_agent_session"

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        session_id = run.execution_properties.get("sessionId")
        return session_id if isinstance(session_id, str) else None

    async def execute(self, run: IntegrationRun) -> None:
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

        try:
            await delete_session(
                name, SESSION_DELETE_METHOD, inputs.sessionId, inputs.userId, token
            )
        except httpx.HTTPStatusError as error:
            raise AgentRuntimeError.from_response(
                error.response,
                f"Could not close session {inputs.sessionId} on agent runtime '{name}'",
            ) from error
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as error:
            # No connection was established, so the session is untouched.
            raise AgentRuntimeError(
                f"Could not reach agent runtime '{name}' to close session {inputs.sessionId}: "
                f"{error}"
            ) from error
        except (httpx.ReadTimeout, httpx.ReadError) as error:
            # The request was written, so the session may already be gone. Closing it again fails
            # with no reason given, so a caller told it did not close would retry into that.
            raise AgentRuntimeError(
                f"Closing session {inputs.sessionId} on agent runtime '{name}' was not answered, "
                f"so whether it closed is unknown. Check before closing it again: {error}"
            ) from error
        except (httpx.HTTPError, json.JSONDecodeError) as error:
            raise AgentRuntimeError(
                f"Could not close session {inputs.sessionId} on agent runtime '{name}': {error}"
            ) from error

        logger.info(f"Closed session {inputs.sessionId} on agent runtime {name}")

        await ocean.port_client.report_run_completed(
            run,
            success=True,
            message=(
                f"Closed session {inputs.sessionId} on {name}, with everything said in it."
            ),
            status_label=CLOSED_STATUS_LABEL,
        )
