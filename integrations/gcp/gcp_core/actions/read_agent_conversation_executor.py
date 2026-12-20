import json
from typing import Any

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun

from gcp_core.actions.abstract_executor import AbstractGCPExecutor
from gcp_core.actions.agent_runtime import DEFAULT_EVENT_COUNT, read_session_events
from gcp_core.actions.exceptions import AgentRuntimeError
from gcp_core.actions.models import ReadAgentConversationInputs
from gcp_core.actions.utils import MAX_AGENT_TEXT_CHARS, access_token

READING_STATUS_LABEL = "Reading conversation"
READ_STATUS_LABEL = "Conversation read"
EMPTY_STATUS_LABEL = "Nothing said yet"


def _turn(event: dict[str, Any]) -> dict[str, Any]:
    """One turn, out of the event that carries it.

    The schema requires `author` and `timestamp` of every event. The text is optional and arrives
    split across parts; `errorMessage` is where a turn that failed says why.
    """
    parts = (event.get("content") or {}).get("parts") or []
    said = " ".join(part["text"] for part in parts if isinstance(part.get("text"), str))
    error = event.get("errorMessage")
    if error:
        said = f"{said} [{error}]" if said else f"[{error}]"
    return {
        "author": event["author"],
        "timestamp": event["timestamp"],
        # A turn reaches Port inside the run's output too, untruncated.
        "text": said[:MAX_AGENT_TEXT_CHARS],
    }


def _transcript(turns: list[dict[str, Any]]) -> str:
    """The conversation as a person reads it."""
    lines = [f"{turn['author']}: {turn['text']}" for turn in turns if turn["text"]]
    return "\n".join(lines)[:MAX_AGENT_TEXT_CHARS]


class ReadAgentConversationExecutor(AbstractGCPExecutor):
    """Read back what was said in a session, without sending anything to the agent.

    No partition key: nothing is changed, so two reads have nothing to queue behind.
    """

    ACTION_NAME = "read_agent_conversation"

    async def execute(self, run: IntegrationRun) -> None:
        inputs = ReadAgentConversationInputs.from_execution_properties(
            run.execution_properties
        )
        name = inputs.agentRuntime
        # Unset reads the endpoint's own default rather than everything.
        wanted = inputs.pageSize or DEFAULT_EVENT_COUNT

        await ocean.port_client.post_run_log(
            run,
            f"Reading session {inputs.sessionId} on agent runtime {name}",
            status_label=READING_STATUS_LABEL,
            should_raise=False,
        )

        token = await access_token()

        try:
            events, complete = await read_session_events(
                name,
                inputs.sessionId,
                wanted,
                inputs.orderBy,
                inputs.filter,
                token,
            )
        except httpx.HTTPStatusError as error:
            raise AgentRuntimeError.from_response(
                error.response,
                f"Could not read session {inputs.sessionId} on agent runtime '{name}'",
            ) from error
        except (httpx.HTTPError, json.JSONDecodeError) as error:
            raise AgentRuntimeError(
                f"Could not read session {inputs.sessionId} on agent runtime '{name}': {error}"
            ) from error

        turns = [_turn(event) for event in events]
        logger.info(
            f"Read {len(turns)} turns from session {inputs.sessionId} on agent runtime {name}"
        )

        if isinstance(run, WorkflowNodeRun):
            # Not pruned of empty values: a step branching on whether anything was said needs
            # the count and the list even when both are empty.
            run.output = {
                "agentRuntime": name,
                "sessionId": inputs.sessionId,
                "turnCount": len(turns),
                "turns": turns,
            }

        if not turns and not complete:
            # The listing offered another page and returned nothing, so no answer was read at all.
            # Reporting an empty conversation would be a claim this run cannot make.
            raise AgentRuntimeError(
                f"The conversation in session {inputs.sessionId} on agent runtime '{name}' could "
                "not be read: the listing offered another page but returned no turns."
            )

        if not turns:
            # Not a failure: a session is opened before anything is said in it.
            await ocean.port_client.report_run_completed(
                run,
                success=True,
                message=(
                    f"Session {inputs.sessionId} on {name} holds no turns matching what was "
                    "asked for."
                ),
                status_label=EMPTY_STATUS_LABEL,
            )
            return

        held = "holds" if complete else "holds at least"
        summary = f"Session {inputs.sessionId} on {name} {held} {len(turns)} turn(s)"
        if not complete:
            summary = f"{summary}, and the listing stopped before its end"
        if complete and len(turns) == wanted:
            # The conversation may run past the count asked for.
            summary = f"{summary}, the most this run asked for"
        transcript = _transcript(turns)

        await ocean.port_client.report_run_completed(
            run,
            success=True,
            message=f"{summary}:\n{transcript}" if transcript else summary,
            status_label=READ_STATUS_LABEL,
        )
