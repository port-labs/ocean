import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote
from uuid import uuid4

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun
from pydantic import Field

from litellm.actions.abstract_executor import CLIENT_ERRORS, AbstractLitellmExecutor
from litellm.actions.utils import EntityId, NonEmptyStr
from litellm.helpers.exceptions import MAX_ERROR_DETAIL_LENGTH, LitellmActionError

SENDING_STATUS_LABEL = "Sending message"
TRIGGER_FAILED_STATUS_LABEL = "Trigger failed"
AGENT_FAILED_STATUS_LABEL = "Agent failed"
REPLIED_STATUS_LABEL = "Agent replied"
TASK_RUNNING_STATUS_LABEL = "Task running"
INPUT_REQUIRED_STATUS_LABEL = "Input required"

# A2A task states that end a task. The proxy forwards whichever protocol
# version the agent server speaks: 0.3 sends `completed`, 1.0 sends
# `TASK_STATE_COMPLETED`, so states are normalized before comparing.
SUCCEEDED_STATES = frozenset({"completed"})
FAILED_STATES = frozenset({"failed", "canceled", "cancelled", "rejected"})
# The agent paused the task until the caller answers it.
WAITING_STATES = frozenset({"input-required", "auth-required"})
# States after which checking the task again would not change the outcome.
FINAL_STATES = SUCCEEDED_STATES | FAILED_STATES | WAITING_STATES

# An agent reply has no size limit, and Port stores it in the run. The
# completion message shows the start of it; the run log and the workflow
# output carry more, capped so an oversized reply cannot make Port reject the
# update that completes the run.
MAX_REPLY_IN_MESSAGE = 2000
MAX_REPLY_IN_LOG = 10_000
MAX_REPLY_IN_OUTPUT = 50_000

# How long a run waits for the agent, unless the timeoutSeconds input says
# otherwise. The proxy itself waits up to 6000 seconds for an agent server
# (DEFAULT_A2A_AGENT_TIMEOUT on 1.113.1), so a longer wait cannot help.
DEFAULT_TIMEOUT_SECONDS = 600
MAX_TIMEOUT_SECONDS = 6000
# How often a task the agent is still working on is checked with tasks/get.
POLL_INTERVAL_SECONDS = 10


def _cap(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n[reply cut at {limit} of {len(text)} characters]"


def a2a_endpoint(agent_id: str) -> str:
    """Return the agent's A2A JSON-RPC endpoint on the proxy.

    The proxy picks the call from the JSON-RPC `method`, so `message/send`
    and `tasks/get` both go here. It is the `url` of the agent card the
    proxy serves.
    """
    return f"a2a/{quote(agent_id, safe='')}"


class TriggerAgentInputs(AbstractActionInput):
    agentId: EntityId
    prompt: NonEmptyStr
    contextId: str | None = None
    taskId: str | None = None
    timeoutSeconds: int | None = Field(default=None, ge=1, le=MAX_TIMEOUT_SECONDS)

    @property
    def timeout(self) -> int:
        return self.timeoutSeconds or DEFAULT_TIMEOUT_SECONDS


def jsonrpc(request_id: str, method: str, params: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}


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
    return jsonrpc(request_id, "message/send", {"message": message})


def _text(parts: object) -> list[str]:
    if not isinstance(parts, list):
        return []
    return [
        part["text"]
        for part in parts
        if isinstance(part, dict) and isinstance(part.get("text"), str)
    ]


def _state(task: dict[str, Any]) -> str:
    status = task.get("status")
    state = status.get("state") if isinstance(status, dict) else None
    if not isinstance(state, str):
        return "unknown"
    return state.lower().removeprefix("task_state_").replace("_", "-")


def read_reply(result: dict[str, Any]) -> tuple[str, str | None, str | None, str]:
    """Return (reply text, context id, task id, state) from a message/send result.

    The agent answers either with a Message, which is a finished turn, or with
    a Task, whose status says whether it finished. A2A 1.0 wraps either one in
    a `message` or `task` key; 0.3, which this request uses, sends it bare.
    """
    for key in ("task", "message"):
        wrapped = result.get(key)
        if isinstance(wrapped, dict) and "parts" not in result:
            result = wrapped
            break
    if "status" not in result:
        text = "\n".join(_text(result.get("parts")))
        return (
            text,
            _str(result.get("contextId")),
            _str(result.get("taskId")),
            "completed",
        )
    status = result.get("status")
    status_message = status.get("message") if isinstance(status, dict) else None
    texts = [
        text
        for artifact in result.get("artifacts") or []
        if isinstance(artifact, dict)
        for text in _text(artifact.get("parts"))
    ]
    if isinstance(status_message, dict):
        texts.extend(_text(status_message.get("parts")))
    return (
        "\n".join(texts),
        _str(result.get("contextId")),
        _str(result.get("id")),
        _state(result),
    )


def _str(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _ids(context_id: str | None, task_id: str | None) -> str:
    ids = [
        f"{name} {value}"
        for name, value in (("contextId", context_id), ("taskId", task_id))
        if value
    ]
    return f" ({', '.join(ids)})" if ids else ""


def _error_message(error: object) -> str:
    """The JSON-RPC error's message, or the whole error when it has none."""
    if isinstance(error, dict):
        message = error.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()
    return json.dumps(error, default=str)[:MAX_ERROR_DETAIL_LENGTH]


@dataclass
class Reply:
    text: str
    context_id: str | None
    task_id: str | None
    state: str


class TriggerAgentExecutor(AbstractLitellmExecutor):
    """Send a message to a LiteLLM agent over A2A and report its reply.

    `message/send` waits for the agent's answer. When the agent answers with a
    task it is still working on, the run checks it with `tasks/get` until it
    ends or `timeoutSeconds` runs out. LiteLLM keeps no session of its own:
    the reply's contextId is the A2A conversation id, and passing it back
    continues the conversation when the agent server supports that.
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
            )
        except httpx.TimeoutException:
            raise LitellmActionError(
                f"LiteLLM agent {inputs.agentId} did not answer within "
                f"{inputs.timeout} seconds. It may still be working on the "
                "message. Raise timeoutSeconds (up to "
                f"{MAX_TIMEOUT_SECONDS}) to wait longer.",
                status_label=TRIGGER_FAILED_STATUS_LABEL,
            )

        stopped = ""
        if reply.state not in FINAL_STATES and reply.task_id:
            reply, stopped = await self._wait_for_task(run, inputs, reply, deadline)

        logger.info(
            "LiteLLM agent {} answered run {} with state {}",
            inputs.agentId,
            run.id,
            reply.state,
        )
        await self._report(run, inputs, reply, stopped)

    async def _call(
        self, agent_id: str, body: dict[str, Any], timeout: float, step: str
    ) -> Reply:
        """Send one JSON-RPC request through the proxy and read the agent's answer."""
        try:
            response = await self.client.send_api_request(
                a2a_endpoint(agent_id),
                method="POST",
                json_data=body,
                timeout=timeout,
            )
        except httpx.TimeoutException:
            # The caller knows how long it waited and says so.
            raise
        except CLIENT_ERRORS as error:
            raise LitellmActionError.from_error(
                error,
                f"Could not {step} LiteLLM agent {agent_id}",
                TRIGGER_FAILED_STATUS_LABEL,
            ) from error
        if not isinstance(response, dict):
            raise LitellmActionError(
                f"LiteLLM agent {agent_id} returned a response that is not a "
                "JSON-RPC object.",
                status_label=TRIGGER_FAILED_STATUS_LABEL,
            )
        rpc_error = response.get("error")
        if rpc_error is not None:
            # The agent server's own JSON-RPC error, forwarded with HTTP 200.
            raise LitellmActionError(
                f"LiteLLM agent {agent_id} returned an error: "
                f"{_error_message(rpc_error)}",
                status_label=AGENT_FAILED_STATUS_LABEL,
            )
        result = response.get("result")
        if not isinstance(result, dict):
            raise LitellmActionError(
                f"LiteLLM agent {agent_id} returned no result.",
                status_label=TRIGGER_FAILED_STATUS_LABEL,
            )
        return Reply(*read_reply(result))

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

    async def _report(
        self,
        run: IntegrationRun,
        inputs: TriggerAgentInputs,
        reply: Reply,
        stopped: str,
    ) -> None:
        text, state = reply.text, reply.state
        if text:
            await ocean.port_client.post_run_log(
                run,
                f"Agent reply:\n{_cap(text, MAX_REPLY_IN_LOG)}",
                should_raise=False,
            )
        if isinstance(run, WorkflowNodeRun):
            run.output.update(
                {
                    "agentId": inputs.agentId,
                    "contextId": reply.context_id,
                    "taskId": reply.task_id,
                    "state": state,
                    "reply": _cap(text, MAX_REPLY_IN_OUTPUT),
                }
            )

        ids = _ids(reply.context_id, reply.task_id)
        if state in FAILED_STATES:
            raise LitellmActionError(
                f"LiteLLM agent {inputs.agentId} ended the task as {state}{ids}."
                + (f" {_cap(text, MAX_REPLY_IN_MESSAGE)}" if text else ""),
                status_label=AGENT_FAILED_STATUS_LABEL,
            )
        if state in SUCCEEDED_STATES:
            shown = _cap(text, MAX_REPLY_IN_MESSAGE) or "(no text in the reply)"
            await ocean.port_client.report_run_completed(
                run,
                True,
                f"LiteLLM agent {inputs.agentId} replied{ids}: {shown}",
                status_label=REPLIED_STATUS_LABEL,
            )
            return
        if state in WAITING_STATES:
            shown = f" {_cap(text, MAX_REPLY_IN_MESSAGE)}" if text else ""
            await ocean.port_client.report_run_completed(
                run,
                True,
                f"LiteLLM agent {inputs.agentId} needs more input to continue the "
                f"task ({state}){ids}.{shown} Run trigger_agent again with this "
                "contextId and taskId to answer it.",
                status_label=INPUT_REQUIRED_STATUS_LABEL,
            )
            return
        # The agent accepted the task but it had not ended when the run stopped
        # waiting. LiteLLM sends no webhook for its outcome.
        reason = f": {stopped}" if stopped else ""
        await ocean.port_client.report_run_completed(
            run,
            True,
            f"LiteLLM agent {inputs.agentId} accepted the message and the task is "
            f"{state}{ids}. The run stopped waiting{reason}. LiteLLM does not "
            "report when the task finishes.",
            status_label=TASK_RUNNING_STATUS_LABEL,
        )
