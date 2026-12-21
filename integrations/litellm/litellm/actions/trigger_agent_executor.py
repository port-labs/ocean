import asyncio
import time
from typing import Annotated, Any

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.models import IntegrationRun
from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError

from litellm.actions.a2a import (
    FINAL_STATES,
    TASK_RUNNING_STATUS_LABEL,
    A2AMessage,
    A2ATask,
    AbstractA2AExecutor,
    JsonRpcRequest,
    MessageSendParams,
    OutgoingMessage,
    SendConfiguration,
    TaskQueryParams,
    TextPart,
)
from litellm.actions.utils import (
    EntityId,
    NonEmptyStr,
    OptionalStr,
    default_when_none,
    optional_str_or_none,
)
from litellm.helpers.exceptions import LitellmActionError

SENDING_STATUS_LABEL = "Sending message"
TRIGGER_FAILED_STATUS_LABEL = "Trigger failed"

# How long a run waits for the agent, unless the timeoutSeconds input says
# otherwise. The proxy itself waits up to 6000 seconds for an agent server
# (DEFAULT_A2A_AGENT_TIMEOUT on 1.113.1), so a longer wait cannot help.
DEFAULT_TIMEOUT_SECONDS = 600
MAX_TIMEOUT_SECONDS = 6000
# How often a task the agent is still working on is checked with tasks/get.
POLL_INTERVAL_SECONDS = 10


class TriggerAgentInputs(AbstractActionInput):
    agentId: EntityId
    prompt: NonEmptyStr
    contextId: OptionalStr = None
    taskId: OptionalStr = None
    timeoutSeconds: Annotated[
        float,
        Field(ge=1, le=MAX_TIMEOUT_SECONDS),
        default_when_none(DEFAULT_TIMEOUT_SECONDS),
    ] = DEFAULT_TIMEOUT_SECONDS
    reportCompletion: Annotated[bool, default_when_none(False)] = False

    @model_validator(mode="after")
    def _task_needs_its_conversation(self) -> "TriggerAgentInputs":
        # A task belongs to one conversation, so the two are sent together.
        if self.taskId and not self.contextId:
            raise PydanticCustomError(
                "task_without_context",
                "taskId needs the contextId of the same conversation; send both "
                "from the earlier reply",
            )
        return self


def build_message_send(inputs: TriggerAgentInputs, request_id: str) -> JsonRpcRequest:
    message = OutgoingMessage(
        parts=[TextPart(text=inputs.prompt)],
        contextId=inputs.contextId,
        # Answers a task that is waiting for input instead of starting a new one.
        taskId=inputs.taskId,
    )
    return JsonRpcRequest(
        id=request_id,
        method="message/send",
        params=MessageSendParams(
            message=message,
            # Without reportCompletion, asks the agent server to answer with
            # the task as soon as it accepts the message instead of when the
            # task ends. A server that ignores the hint still answers in full,
            # and that answer is reported.
            configuration=(
                None if inputs.reportCompletion else SendConfiguration(blocking=False)
            ),
        ),
    )


class TriggerAgentExecutor(AbstractA2AExecutor):
    """Send a message to a LiteLLM agent over A2A and report its reply.

    With `reportCompletion`, `message/send` waits for the agent's answer, and
    when the agent answers with a task it is still working on, the run checks
    it with `tasks/get` until it ends or `timeoutSeconds` runs out. Without
    it, the message is sent non-blocking and the run completes with the task
    the agent returns, which `get_task` can check later.

    LiteLLM keeps no session of its own: the reply's contextId is the A2A
    conversation id, and passing it back continues the conversation when the
    agent server supports that.
    """

    ACTION_NAME = "trigger_agent"

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        # Messages in one conversation are sent in order; new conversations
        # run in parallel.
        return optional_str_or_none(run.execution_properties.get("contextId"))

    async def execute(self, run: IntegrationRun) -> None:
        inputs = TriggerAgentInputs.from_execution_properties(run.execution_properties)
        deadline = time.monotonic() + inputs.timeoutSeconds

        await ocean.port_client.post_run_log(
            run,
            f"Sending a message to LiteLLM agent {inputs.agentId}",
            status_label=SENDING_STATUS_LABEL,
            should_raise=False,
        )

        try:
            reply = await self._call(
                inputs.agentId,
                build_message_send(inputs, run.id),
                inputs.timeoutSeconds,
                "send the message to",
                TRIGGER_FAILED_STATUS_LABEL,
            )
        except httpx.TimeoutException:
            raise LitellmActionError(
                f"LiteLLM agent {inputs.agentId} did not answer within "
                f"{inputs.timeoutSeconds:g} seconds. It may still be working on the "
                "message. Raise timeoutSeconds (up to "
                f"{MAX_TIMEOUT_SECONDS}) to wait longer.",
                status_label=TRIGGER_FAILED_STATUS_LABEL,
            )

        unfinished = "reportCompletion is false, so the run did not wait for it to end."
        if inputs.reportCompletion and reply.state not in FINAL_STATES:
            unfinished = "The agent sent no taskId, so the run cannot check it."
            if isinstance(reply, A2ATask) and reply.id:
                reply, stopped = await self._wait_for_task(run, inputs, reply, deadline)
                unfinished = f"The run stopped waiting: {stopped}."
        if reply.task_id:
            unfinished += " Run get_task with this agentId and taskId to check it."

        logger.info(
            "LiteLLM agent {} answered run {} with state {}",
            inputs.agentId,
            run.id,
            reply.state,
        )
        await self._report(run, inputs.agentId, reply, unfinished)

    async def _wait_for_task(
        self,
        run: IntegrationRun,
        inputs: TriggerAgentInputs,
        reply: A2ATask,
        deadline: float,
    ) -> tuple[A2ATask | A2AMessage, str]:
        """Check a task with tasks/get until it ends, needs input, or time runs out.

        Returns the latest reply and, when the task had not ended, why the
        run stopped waiting.
        """
        await ocean.port_client.post_run_log(
            run,
            f"LiteLLM agent {inputs.agentId} is working on task {reply.task_id} "
            f"({reply.state}). Checking it every {POLL_INTERVAL_SECONDS} seconds "
            f"for up to {inputs.timeoutSeconds:g} seconds.",
            status_label=TASK_RUNNING_STATUS_LABEL,
            should_raise=False,
        )
        task_id = reply.id or ""
        attempt = 0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return (
                    reply,
                    f"it was still {reply.state} after {inputs.timeoutSeconds:g} seconds",
                )
            await asyncio.sleep(min(POLL_INTERVAL_SECONDS, remaining))
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return (
                    reply,
                    f"it was still {reply.state} after {inputs.timeoutSeconds:g} seconds",
                )
            attempt += 1
            try:
                latest = await self._call(
                    inputs.agentId,
                    JsonRpcRequest(
                        id=f"{run.id}-{attempt}",
                        method="tasks/get",
                        params=TaskQueryParams(id=task_id),
                    ),
                    remaining,
                    "check the task of",
                    TRIGGER_FAILED_STATUS_LABEL,
                )
            except httpx.TimeoutException:
                return (
                    reply,
                    f"it was still {reply.state} after {inputs.timeoutSeconds:g} seconds",
                )
            except LitellmActionError as error:
                # The agent server may not implement tasks/get. The message was
                # accepted, so the run reports the task rather than failing.
                return reply, f"the task could not be checked: {error}"
            if isinstance(latest, A2AMessage):
                # A finished turn instead of the task: nothing left to check.
                return latest, ""
            reply = _carry_over(reply, latest)
            if reply.state in FINAL_STATES:
                return reply, ""


def _carry_over(earlier: A2ATask, latest: A2ATask) -> A2ATask:
    """Keep what an agent server leaves out of a tasks/get answer.

    Some servers return only the task's status, so its ids and, when the
    latest answer has no text, the earlier reply are kept.
    """
    update: dict[str, Any] = {
        "id": latest.id or earlier.id,
        "contextId": latest.contextId or earlier.contextId,
    }
    if not latest.text:
        update["artifacts"] = earlier.artifacts
        update["status"] = latest.status.model_copy(
            update={"message": earlier.status.message}
        )
    return latest.model_copy(update=update)
