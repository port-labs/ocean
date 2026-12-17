"""A2A calls through the LiteLLM proxy, shared by trigger_agent and get_task."""

import json
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun

from litellm.actions.abstract_executor import CLIENT_ERRORS, AbstractLitellmExecutor
from litellm.helpers.exceptions import MAX_ERROR_DETAIL_LENGTH, LitellmActionError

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


def jsonrpc(request_id: str, method: str, params: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}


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
    """Return (reply text, context id, task id, state) from an A2A result.

    The agent answers either with a Message, which is a finished turn, or with
    a Task, whose status says whether it finished. A2A 1.0 wraps either one in
    a `message` or `task` key; 0.3, which these requests use, sends it bare.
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


class AbstractA2AExecutor(AbstractLitellmExecutor):
    """Base for actions that talk to an agent over A2A through the proxy."""

    async def _call(
        self,
        agent_id: str,
        body: dict[str, Any],
        timeout: float,
        step: str,
        failure_label: str,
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
                failure_label,
            ) from error
        if not isinstance(response, dict):
            raise LitellmActionError(
                f"LiteLLM agent {agent_id} returned a response that is not a "
                "JSON-RPC object.",
                status_label=failure_label,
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
                status_label=failure_label,
            )
        return Reply(*read_reply(result))

    async def _report(
        self,
        run: IntegrationRun,
        agent_id: str,
        reply: Reply,
        unfinished: str,
    ) -> None:
        """Complete the run from the task's state.

        A failed task fails the run. A completed task, or one waiting for
        input, succeeds with the reply. A task still in progress succeeds too,
        with `unfinished` saying why the run did not wait for it to end.
        """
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
                    "agentId": agent_id,
                    "contextId": reply.context_id,
                    "taskId": reply.task_id,
                    "state": state,
                    "reply": _cap(text, MAX_REPLY_IN_OUTPUT),
                }
            )

        ids = _ids(reply.context_id, reply.task_id)
        if state in FAILED_STATES:
            raise LitellmActionError(
                f"LiteLLM agent {agent_id} ended the task as {state}{ids}."
                + (f" {_cap(text, MAX_REPLY_IN_MESSAGE)}" if text else ""),
                status_label=AGENT_FAILED_STATUS_LABEL,
            )
        if state in SUCCEEDED_STATES:
            shown = _cap(text, MAX_REPLY_IN_MESSAGE) or "(no text in the reply)"
            await ocean.port_client.report_run_completed(
                run,
                True,
                f"LiteLLM agent {agent_id} replied{ids}: {shown}",
                status_label=REPLIED_STATUS_LABEL,
            )
            return
        if state in WAITING_STATES:
            shown = f" {_cap(text, MAX_REPLY_IN_MESSAGE)}" if text else ""
            await ocean.port_client.report_run_completed(
                run,
                True,
                f"LiteLLM agent {agent_id} needs more input to continue the "
                f"task ({state}){ids}.{shown} Run trigger_agent again with this "
                "contextId and taskId to answer it.",
                status_label=INPUT_REQUIRED_STATUS_LABEL,
            )
            return
        await ocean.port_client.report_run_completed(
            run,
            True,
            f"The task of LiteLLM agent {agent_id} is {state}{ids}. {unfinished}",
            status_label=TASK_RUNNING_STATUS_LABEL,
        )
