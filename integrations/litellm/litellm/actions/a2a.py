"""A2A calls through the LiteLLM proxy, shared by trigger_agent and get_task."""

from typing import Annotated, Literal
from urllib.parse import quote
from uuid import uuid4

import httpx
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun
from pydantic import (
    BaseModel,
    Discriminator,
    Field,
    Tag,
    ValidationError,
    field_validator,
)

from litellm.actions.abstract_executor import CLIENT_ERRORS, AbstractLitellmExecutor
from litellm.helpers.exceptions import LitellmActionError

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


def cap_text(text: str, limit: int, label: str = "reply") -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n[{label} cut at {limit} of {len(text)} characters]"


def a2a_endpoint(agent_id: str) -> str:
    """Return the agent's A2A JSON-RPC endpoint on the proxy.

    The proxy picks the call from the JSON-RPC `method`, so `message/send`
    and `tasks/get` both go here. It is the `url` of the agent card the
    proxy serves.
    """
    return f"a2a/{quote(agent_id, safe='')}"


class TextPart(BaseModel):
    kind: Literal["text"] = "text"
    text: str


class OutgoingMessage(BaseModel):
    """The message a run sends to the agent (A2A 0.3 `Message`)."""

    role: Literal["user"] = "user"
    messageId: str = Field(default_factory=lambda: str(uuid4()))
    parts: list[TextPart]
    contextId: str | None = None
    taskId: str | None = None


class SendConfiguration(BaseModel):
    blocking: bool


class MessageSendParams(BaseModel):
    message: OutgoingMessage
    configuration: SendConfiguration | None = None


class TaskQueryParams(BaseModel):
    id: str


class JsonRpcRequest(BaseModel):
    """An A2A JSON-RPC request. Unset optional fields are left out."""

    jsonrpc: Literal["2.0"] = "2.0"
    id: str
    method: Literal["message/send", "tasks/get"]
    params: MessageSendParams | TaskQueryParams


class Part(BaseModel):
    # Only text parts carry a reply; file and data parts have no `text`.
    text: str | None = None


def _texts(parts: list[Part]) -> list[str]:
    return [part.text for part in parts if part.text is not None]


class A2AMessage(BaseModel):
    """A finished turn: the agent answered without a task to track."""

    parts: list[Part] = []
    contextId: str | None = None
    taskId: str | None = None

    @property
    def text(self) -> str:
        return "\n".join(_texts(self.parts))

    @property
    def state(self) -> str:
        return "completed"

    @property
    def task_id(self) -> str | None:
        return self.taskId


class TaskStatus(BaseModel):
    state: str = "unknown"
    message: A2AMessage | None = None

    @field_validator("state", mode="before")
    @classmethod
    def _normalize(cls, value: object) -> object:
        # 0.3 sends `input-required`, 1.0 sends `TASK_STATE_INPUT_REQUIRED`.
        if not isinstance(value, str):
            return "unknown"
        return value.lower().removeprefix("task_state_").replace("_", "-")


class Artifact(BaseModel):
    parts: list[Part] = []


class A2ATask(BaseModel):
    id: str | None = None
    contextId: str | None = None
    status: TaskStatus = TaskStatus()
    artifacts: list[Artifact] = []

    @property
    def text(self) -> str:
        texts = [text for artifact in self.artifacts for text in _texts(artifact.parts)]
        if self.status.message:
            texts.extend(_texts(self.status.message.parts))
        return "\n".join(texts)

    @property
    def state(self) -> str:
        return self.status.state

    @property
    def task_id(self) -> str | None:
        return self.id


def _result_kind(value: object) -> str:
    return "task" if isinstance(value, dict) and "status" in value else "message"


# The agent answers either with a Message, a finished turn, or with a Task,
# whose status says whether it finished.
A2AResult = Annotated[
    Annotated[A2ATask, Tag("task")] | Annotated[A2AMessage, Tag("message")],
    Discriminator(_result_kind),
]


class JsonRpcError(BaseModel):
    code: int | None = None
    message: str | None = None

    def describe(self) -> str:
        if self.message and self.message.strip():
            return self.message.strip()
        return f"JSON-RPC error {self.code}" if self.code is not None else "no message"


class JsonRpcResponse(BaseModel):
    result: A2AResult | None = None
    error: JsonRpcError | None = None

    @field_validator("result", mode="before")
    @classmethod
    def _unwrap(cls, value: object) -> object:
        # A2A 1.0 wraps the result in a `task` or `message` key; 0.3, which
        # these requests use, sends it bare.
        if isinstance(value, dict) and "parts" not in value:
            for key in ("task", "message"):
                if isinstance(value.get(key), dict):
                    return value[key]
        return value


def _ids(context_id: str | None, task_id: str | None) -> str:
    ids = [
        f"{name} {value}"
        for name, value in (("contextId", context_id), ("taskId", task_id))
        if value
    ]
    return f" ({', '.join(ids)})" if ids else ""


class AbstractA2AExecutor(AbstractLitellmExecutor):
    """Base for actions that talk to an agent over A2A through the proxy."""

    async def _call(
        self,
        agent_id: str,
        request: JsonRpcRequest,
        timeout: float,
        step: str,
        failure_label: str,
    ) -> A2ATask | A2AMessage:
        """Send one JSON-RPC request through the proxy and read the agent's answer."""
        try:
            response = await self.client.send_api_request(
                a2a_endpoint(agent_id),
                method="POST",
                json_data=request.model_dump(exclude_none=True),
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
        try:
            parsed = JsonRpcResponse.model_validate(response)
        except ValidationError:
            raise LitellmActionError(
                f"LiteLLM agent {agent_id} returned a response that is not a "
                "JSON-RPC result.",
                status_label=failure_label,
            )
        if parsed.error is not None:
            # The agent server's own JSON-RPC error, forwarded with HTTP 200.
            raise LitellmActionError(
                f"LiteLLM agent {agent_id} returned an error: "
                f"{parsed.error.describe()}",
                status_label=AGENT_FAILED_STATUS_LABEL,
            )
        if parsed.result is None:
            raise LitellmActionError(
                f"LiteLLM agent {agent_id} returned no result.",
                status_label=failure_label,
            )
        return parsed.result

    async def _report(
        self,
        run: IntegrationRun,
        agent_id: str,
        reply: A2ATask | A2AMessage,
        unfinished: str,
        task_id: str | None = None,
    ) -> None:
        """Complete the run from the task's state.

        A failed task fails the run. A completed task, or one waiting for
        input, succeeds with the reply. A task still in progress succeeds too,
        with `unfinished` saying why the run did not wait for it to end.
        `task_id` stands in for an id the agent left out of its answer.
        """
        text, state = reply.text, reply.state
        task_id = reply.task_id or task_id
        if text:
            await ocean.port_client.post_run_log(
                run,
                f"Agent reply:\n{cap_text(text, MAX_REPLY_IN_LOG)}",
                should_raise=False,
            )
        if isinstance(run, WorkflowNodeRun):
            run.output.update(
                {
                    "agentId": agent_id,
                    "contextId": reply.contextId,
                    "taskId": task_id,
                    "state": state,
                    "reply": cap_text(text, MAX_REPLY_IN_OUTPUT),
                }
            )

        ids = _ids(reply.contextId, task_id)
        if state in FAILED_STATES:
            raise LitellmActionError(
                f"LiteLLM agent {agent_id} ended the task as {state}{ids}."
                + (f" {cap_text(text, MAX_REPLY_IN_MESSAGE)}" if text else ""),
                status_label=AGENT_FAILED_STATUS_LABEL,
            )
        if state in SUCCEEDED_STATES:
            shown = cap_text(text, MAX_REPLY_IN_MESSAGE) or "(no text in the reply)"
            await ocean.port_client.report_run_completed(
                run,
                True,
                f"LiteLLM agent {agent_id} replied{ids}: {shown}",
                status_label=REPLIED_STATUS_LABEL,
            )
            return
        if state in WAITING_STATES:
            shown = f" {cap_text(text, MAX_REPLY_IN_MESSAGE)}" if text else ""
            answer = (
                " Run trigger_agent again with this contextId and taskId to answer it."
                if reply.contextId and task_id
                else ""
            )
            await ocean.port_client.report_run_completed(
                run,
                True,
                f"LiteLLM agent {agent_id} needs more input to continue the "
                f"task ({state}){ids}.{shown}{answer}",
                status_label=INPUT_REQUIRED_STATUS_LABEL,
            )
            return
        await ocean.port_client.report_run_completed(
            run,
            True,
            f"The task of LiteLLM agent {agent_id} is {state}{ids}. {unfinished}",
            status_label=TASK_RUNNING_STATUS_LABEL,
        )
