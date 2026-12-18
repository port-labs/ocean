import asyncio
import re
from typing import Any, Self
from uuid import uuid4

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.handlers.webhook.abstract_webhook_processor import (
    AbstractWebhookProcessor,
)
from port_ocean.core.models import IntegrationRun
from pydantic import ConfigDict, Field, field_validator, model_validator

from gcp_core.actions.exceptions import (
    AgentNotTriggerableError,
    AgentTaskFailedError,
    AgentTaskTimedOutError,
    MissingAccessTokenError,
    SendAgentMessageError,
    SessionNotSupportedError,
    WaitNotSupportedError,
)
from gcp_core.agent_runtime import read_engine, read_task, send_message
from gcp_core.utils import cloud_platform_token

A2A_API_MODE = "a2a_extension"
STREAMING_API_MODES = frozenset({"stream", "async_stream"})
MESSAGE_API_MODES = STREAMING_API_MODES | {A2A_API_MODE}

A2A_MESSAGE_SEND_ENDPOINT = "/a2a/v1/message:send"
STREAM_QUERY_ENDPOINT = ":streamQuery"

# What an engine deployed with google-adk publishes. `spec.agentFramework` decides these names
# rather than the platform, so an agent built any other way is reached through `classMethod`.
MESSAGE_METHOD_PREFERENCE = (
    "stream_query",
    "async_stream_query",
    "streaming_agent_run_with_events",
)

RESOURCE_NAME_PATTERN = re.compile(
    r"^projects/[^/]+/locations/[^/]+/reasoningEngines/[^/]+$"
)

# Google classifies completed, failed, cancelled and rejected as terminal, and input- and
# auth-required as interrupted: the agent is waiting on a person, so polling past them is pointless.
TASK_STATE_COMPLETED = "TASK_STATE_COMPLETED"
TERMINAL_TASK_STATES = frozenset(
    {
        TASK_STATE_COMPLETED,
        "TASK_STATE_FAILED",
        "TASK_STATE_CANCELED",
        "TASK_STATE_REJECTED",
    }
)
INTERRUPTED_TASK_STATES = frozenset(
    {"TASK_STATE_INPUT_REQUIRED", "TASK_STATE_AUTH_REQUIRED"}
)
SETTLED_TASK_STATES = TERMINAL_TASK_STATES | INTERRUPTED_TASK_STATES

# An A2A send answers with a task and returns. A streaming send may hold the connection open while
# the agent works, so it gets the shared client's own default rather than a shorter bound.
A2A_SEND_TIMEOUT = 10.0
STREAM_SEND_TIMEOUT = 60.0

POLL_INTERVAL_SECONDS = 5.0
MAX_POLL_ATTEMPTS = 120  # 10 minutes at the default interval

# The run message carries the agent's own words, and the client facade truncates nothing.
MAX_AGENT_TEXT_CHARS = 2000

SENDING_STATUS_LABEL = "Sending message"
SENT_STATUS_LABEL = "Message sent"
WAITING_STATUS_LABEL = "Agent working"
COMPLETED_STATUS_LABEL = "Agent finished"
INPUT_REQUIRED_STATUS_LABEL = "Input required"


class SendAgentMessageInputs(AbstractActionInput):
    model_config = ConfigDict(strict=True)

    agentRuntime: str = Field(min_length=1)
    message: str = Field(min_length=1)
    sessionId: str | None = None
    userId: str | None = None
    classMethod: str | None = None
    waitForCompletion: bool = False

    @field_validator("agentRuntime")
    @classmethod
    def validate_resource_name(cls, value: str) -> str:
        if not RESOURCE_NAME_PATTERN.match(value):
            raise ValueError(
                "agentRuntime must be an Agent Runtime resource name, "
                "projects/{project}/locations/{location}/reasoningEngines/{engine}"
            )
        return value

    @model_validator(mode="after")
    def require_user_for_session(self) -> Self:
        # A session is addressed by user and session together, and reading one under the wrong user
        # answers with an empty success rather than an error, so the per-run default of `userId`
        # cannot continue a conversation.
        if self.sessionId and not self.userId:
            raise ValueError("userId is required when continuing a session")
        return self

    def to_a2a_body(self) -> dict[str, Any]:
        """The A2A message envelope. The parts are `content` and `role` takes its enum form, as the
        endpoint echoes them back — the `A2aTaskMessage` schema spells both differently.
        """
        return {
            "message": {
                "role": "ROLE_USER",
                "messageId": str(uuid4()),
                "content": [{"text": self.message}],
            }
        }

    def to_class_method_body(self, class_method: str, user_id: str) -> dict[str, Any]:
        method_input: dict[str, Any] = {"message": self.message, "user_id": user_id}
        if self.sessionId:
            method_input["session_id"] = self.sessionId
        return {"classMethod": class_method, "input": method_input}


def _select_method(
    engine: dict[str, Any], name: str, override: str | None
) -> dict[str, Any]:
    """The engine's own methods decide the transport, so one is chosen before anything is sent.

    An override is honoured only when the method it names can carry a message: the remaining modes
    are served by an endpoint that takes different arguments entirely.
    """
    methods: list[dict[str, Any]] = engine["spec"].get("classMethods", [])
    published = {method["name"]: method for method in methods}

    if override is not None:
        chosen = published.get(override)
        if chosen is None:
            raise AgentNotTriggerableError(
                f"Agent runtime '{name}' publishes no method named '{override}'. "
                f"It publishes: {sorted(published) or 'nothing'}"
            )
        if chosen["api_mode"] not in MESSAGE_API_MODES:
            raise AgentNotTriggerableError(
                f"Method '{override}' on agent runtime '{name}' does not accept a message."
            )
        return chosen

    for method in methods:
        if method["api_mode"] == A2A_API_MODE:
            return method

    # `api_mode` decides what can carry a message; the preference list only orders those.
    streaming = [m for m in methods if m["api_mode"] in STREAMING_API_MODES]
    for preferred in MESSAGE_METHOD_PREFERENCE:
        for method in streaming:
            if method["name"] == preferred:
                return method
    if streaming:
        return streaming[0]

    raise AgentNotTriggerableError(
        f"Agent runtime '{name}' publishes no method a message can be sent through. "
        f"It publishes: {sorted(published) or 'nothing'}. Name one with classMethod if it "
        "accepts a message under another name."
    )


def _reported_error(body: dict[str, Any] | None) -> str | None:
    """A send can be refused inside a successful response, so the body decides and not the status.

    Two spellings: flat `code` and `message` at the top level, and the API's `{"error": {...}}`
    envelope.
    """
    if not body:
        return None
    error = body.get("error")
    if isinstance(error, dict):
        message = error.get("message")
        return str(message) if message else "an unspecified error"
    if body.get("code") is not None and body.get("message") is not None:
        return str(body["message"])
    return None


def _task_state(task: dict[str, Any]) -> str | None:
    return task.get("status", {}).get("state")


def _task_text(task: dict[str, Any]) -> str:
    """Whatever the agent said about the task, which is where a failure explains itself. Optional:
    every reading carries a state, only some carry a message."""
    content = task.get("status", {}).get("message", {}).get("content", [])
    texts = [part["text"] for part in content if isinstance(part.get("text"), str)]
    joined = " ".join(texts)
    return joined[:MAX_AGENT_TEXT_CHARS] if joined else ""


async def _poll_task(
    name: str, task_id: str, token: str, attempt: int
) -> dict[str, Any] | None:
    """One reading, or `None` when the reading itself failed. The task is unaffected by our
    inability to read it, so a transient error costs this attempt rather than the whole wait.
    """
    try:
        return await read_task(name, task_id, token)
    except Exception as error:
        logger.warning(
            f"Failed to read task {task_id} on agent runtime {name} "
            f"(attempt {attempt}): {error}"
        )
        return None


async def _wait_for_task(name: str, task_id: str, token: str) -> dict[str, Any]:
    """Polls until the task settles. A state this does not recognise is never read as settled, so
    an unexpected one times out rather than passing for success."""
    last_state = "unread"
    for attempt in range(1, MAX_POLL_ATTEMPTS + 1):
        task = await _poll_task(name, task_id, token, attempt)
        if task is not None:
            last_state = _task_state(task) or "stateless"
            logger.debug(
                f"Task {task_id} on agent runtime {name} reads {last_state} "
                f"(attempt {attempt})"
            )
            if last_state in SETTLED_TASK_STATES:
                logger.info(
                    f"Task {task_id} on agent runtime {name} settled as {last_state} "
                    f"after {attempt} poll(s)"
                )
                return task
        if attempt < MAX_POLL_ATTEMPTS:
            await asyncio.sleep(POLL_INTERVAL_SECONDS)

    raise AgentTaskTimedOutError(
        f"Timed out waiting for task {task_id} on agent runtime '{name}' after "
        f"{int(MAX_POLL_ATTEMPTS * POLL_INTERVAL_SECONDS)}s; it last read {last_state}"
    )


def _delivery_summary(
    name: str, via: str, session_id: str | None, body: dict[str, Any] | None
) -> str:
    """Reports what was handed over, not what the agent answered: the agent's own reply arrives
    later, and a task's state here is its state at the moment the send was accepted.

    A streaming send can answer `200` with no body at all, which is indistinguishable from a
    fire-and-forget success and is therefore not claimed as delivery.
    """
    summary = (
        f"Message sent to {name} via {via}"
        if body is None
        else f"Message delivered to {name} via {via}"
    )
    if session_id:
        summary = f"{summary}, session {session_id}"

    task = (body or {}).get("task")
    if task:
        summary = f"{summary}, task {task['id']} ({_task_state(task)})"
    return summary


class SendAgentMessageExecutor(AbstractExecutor):
    ACTION_NAME = "send_agent_message"
    WEBHOOK_PROCESSOR_CLASS: type[AbstractWebhookProcessor] | None = None

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        # Turns within a conversation are ordered, so runs carrying a session run in sequence. This
        # runs outside the code that reports failures, so anything unusable reads as None.
        session_id = run.execution_properties.get("sessionId")
        return session_id if isinstance(session_id, str) else None

    async def is_close_to_rate_limit(self, run: IntegrationRun) -> bool:
        """`aiplatform` publishes no quota headers, and the only limiter the integration builds
        paces Cloud Asset. Raising here would escape the run's error reporting."""
        return False

    async def get_remaining_seconds_until_rate_limit(
        self, run: IntegrationRun
    ) -> float:
        return 0.0

    async def execute(self, run: IntegrationRun) -> None:
        inputs = SendAgentMessageInputs.from_execution_properties(
            run.execution_properties
        )
        name = inputs.agentRuntime

        await ocean.port_client.post_run_log(
            run,
            f"Sending a message to agent runtime {name}",
            status_label=SENDING_STATUS_LABEL,
            should_raise=False,
        )

        token = await cloud_platform_token.get()
        if not token:
            raise MissingAccessTokenError(
                "The integration's credentials returned no Google access token"
            )

        try:
            engine = await read_engine(name, token)
        except httpx.HTTPStatusError as error:
            raise SendAgentMessageError.from_response(
                error.response, f"Could not read agent runtime '{name}'"
            ) from error

        method = _select_method(engine, name, inputs.classMethod)

        if method["api_mode"] == A2A_API_MODE:
            if inputs.sessionId:
                raise SessionNotSupportedError(
                    f"Agent runtime '{name}' is reached over A2A, which threads a conversation by "
                    "task context rather than by session. Remove sessionId."
                )
            endpoint = A2A_MESSAGE_SEND_ENDPOINT
            payload = inputs.to_a2a_body()
            via = "A2A"
            send_timeout = A2A_SEND_TIMEOUT
        else:
            endpoint = STREAM_QUERY_ENDPOINT
            payload = inputs.to_class_method_body(
                method["name"], inputs.userId or run.id
            )
            via = method["name"]
            send_timeout = STREAM_SEND_TIMEOUT

        try:
            body = await send_message(name, endpoint, payload, token, send_timeout)
        except httpx.HTTPStatusError as error:
            raise SendAgentMessageError.from_response(
                error.response, f"Could not send a message to agent runtime '{name}'"
            ) from error

        # A 2xx means accepted, not arrived. Before the wait branch, so a refused send reports
        # itself rather than a transport that carries no task.
        reported = _reported_error(body)
        if reported:
            raise SendAgentMessageError(
                f"Agent runtime '{name}' answered the message with an error: {reported}"
            )

        logger.info(f"Sent a message to agent runtime {name} via {via}")

        if not inputs.waitForCompletion:
            await ocean.port_client.report_run_completed(
                run,
                success=True,
                message=_delivery_summary(name, via, inputs.sessionId, body),
                status_label=SENT_STATUS_LABEL,
            )
            return

        task = (body or {}).get("task")
        task_id = task.get("id") if task else None
        if not task_id:
            raise WaitNotSupportedError(
                f"Agent runtime '{name}' was reached over {via}, which answers with no task and "
                "carries no state to wait on. Unset waitForCompletion, or send to an agent that "
                "speaks A2A."
            )

        await ocean.port_client.post_run_log(
            run,
            f"Waiting for task {task_id} on agent runtime {name}",
            status_label=WAITING_STATUS_LABEL,
            should_raise=False,
        )

        settled = await _wait_for_task(name, task_id, token)
        state = _task_state(settled)
        said = _task_text(settled)

        if state != TASK_STATE_COMPLETED:
            raise AgentTaskFailedError(
                f"Task {task_id} on agent runtime '{name}' ended as {state}"
                + (f": {said}" if said else ""),
                status_label=(
                    INPUT_REQUIRED_STATUS_LABEL
                    if state in INTERRUPTED_TASK_STATES
                    else None
                ),
            )

        await ocean.port_client.report_run_completed(
            run,
            success=True,
            message=f"Task {task_id} on {name} completed"
            + (f": {said}" if said else ""),
            status_label=COMPLETED_STATUS_LABEL,
        )
