import asyncio
import time
from typing import Any
from uuid import uuid4

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.models import IntegrationRun
from pydantic import Field

from litellm.actions.a2a import (
    FINAL_STATES,
    TASK_RUNNING_STATUS_LABEL,
    AbstractA2AExecutor,
    Reply,
    jsonrpc,
)
from litellm.actions.utils import EntityId, NonEmptyStr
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
    contextId: str | None = None
    taskId: str | None = None
    timeoutSeconds: int | None = Field(default=None, ge=1, le=MAX_TIMEOUT_SECONDS)
    reportCompletion: bool = False

    @property
    def timeout(self) -> int:
        return self.timeoutSeconds or DEFAULT_TIMEOUT_SECONDS


def build_message_send(inputs: TriggerAgentInputs, request_id: str) -> dict[str, Any]:
    message: dict[str, Any] = {
        "role": "user",
        "messageId": str(uuid4()),
        "parts": [{"kind": "text", "text": inputs.prompt}],
    }
    if inputs.contextId and inputs.contextId.strip():
        message["contextId"] = inputs.contextId.strip()
    if inputs.taskId and inputs.taskId.strip():
        # Answers a task that is waiting for input instead of starting a new one.
        message["taskId"] = inputs.taskId.strip()
    params: dict[str, Any] = {"message": message}
    if not inputs.reportCompletion:
        # Asks the agent server to answer with the task as soon as it accepts
        # the message instead of when the task ends. A server that ignores
        # the hint still answers in full, and that answer is reported.
        params["configuration"] = {"blocking": False}
    return jsonrpc(request_id, "message/send", params)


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
        context_id = run.execution_properties.get("contextId")
        if not isinstance(context_id, str) or not context_id.strip():
            return None
        return context_id.strip()

    async def execute(self, run: IntegrationRun) -> None:
        inputs = TriggerAgentInputs.from_execution_properties(run.execution_properties)
        deadline = time.monotonic() + inputs.timeout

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
                inputs.timeout,
                "send the message to",
                TRIGGER_FAILED_STATUS_LABEL,
            )
        except httpx.TimeoutException:
            raise LitellmActionError(
                f"LiteLLM agent {inputs.agentId} did not answer within "
                f"{inputs.timeout} seconds. It may still be working on the "
                "message. Raise timeoutSeconds (up to "
                f"{MAX_TIMEOUT_SECONDS}) to wait longer.",
                status_label=TRIGGER_FAILED_STATUS_LABEL,
            )

        unfinished = "reportCompletion is false, so the run did not wait for it to end."
        if inputs.reportCompletion and reply.state not in FINAL_STATES:
            unfinished = "The agent sent no taskId, so the run cannot check it."
            if reply.task_id:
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
        reply: Reply,
        deadline: float,
    ) -> tuple[Reply, str]:
        """Check a task with tasks/get until it ends, needs input, or time runs out.

        Returns the latest reply and, when the task had not ended, why the
        run stopped waiting.
        """
        await ocean.port_client.post_run_log(
            run,
            f"LiteLLM agent {inputs.agentId} is working on task {reply.task_id} "
            f"({reply.state}). Checking it every {POLL_INTERVAL_SECONDS} seconds "
            f"for up to {inputs.timeout} seconds.",
            status_label=TASK_RUNNING_STATUS_LABEL,
            should_raise=False,
        )
        task_id = reply.task_id or ""
        attempt = 0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return (
                    reply,
                    f"it was still {reply.state} after {inputs.timeout} seconds",
                )
            await asyncio.sleep(min(POLL_INTERVAL_SECONDS, remaining))
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return (
                    reply,
                    f"it was still {reply.state} after {inputs.timeout} seconds",
                )
            attempt += 1
            try:
                latest = await self._call(
                    inputs.agentId,
                    jsonrpc(f"{run.id}-{attempt}", "tasks/get", {"id": task_id}),
                    remaining,
                    "check the task of",
                    TRIGGER_FAILED_STATUS_LABEL,
                )
            except httpx.TimeoutException:
                return (
                    reply,
                    f"it was still {reply.state} after {inputs.timeout} seconds",
                )
            except LitellmActionError as error:
                # The agent server may not implement tasks/get. The message was
                # accepted, so the run reports the task rather than failing.
                return reply, f"the task could not be checked: {error}"
            reply = Reply(
                latest.text or reply.text,
                latest.context_id or reply.context_id,
                latest.task_id or reply.task_id,
                latest.state,
            )
            if reply.state in FINAL_STATES:
                return reply, ""
