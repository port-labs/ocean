import json
from typing import Any
from uuid import uuid4

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun
from pydantic import ValidationError

from gcp_core.actions.abstract_executor import AbstractGCPExecutor
from gcp_core.actions.agent_runtime import (
    A2A_MESSAGE_SEND_ENDPOINT,
    AGENT_TURN_TIMEOUT,
    QUERY_ENDPOINT,
    STREAM_QUERY_ENDPOINT,
    read_engine,
    read_session,
    send_message,
)
from gcp_core.actions.exceptions import (
    AgentNotTriggerableError,
    AgentRuntimeError,
    SendAgentMessageIndeterminateError,
    SessionNotFoundError,
    SessionNotSupportedError,
    error_message,
)
from gcp_core.actions.models import (
    AgentRuntimeEngine,
    PublishedMethod,
    SendAgentMessageInputs,
)
from gcp_core.actions.utils import MAX_AGENT_TEXT_CHARS, access_token

A2A_API_MODE = "a2a_extension"
STREAMING_API_MODES = frozenset({"stream", "async_stream"})

# `spec.agentFramework` decides these names rather than the platform, so an agent built any other
# way is reached through `classMethod`.
SESSION_READ_METHOD = "get_session"

SENDING_STATUS_LABEL = "Sending message"
SENT_STATUS_LABEL = "Message sent"
ANSWERED_STATUS_LABEL = "Agent answered"


def _select_method(
    engine: AgentRuntimeEngine, name: str, override: str | None
) -> PublishedMethod:
    """The engine's own methods decide the transport, so one is chosen before anything is sent.

    A2A is preferred where it is published, because an engine serving it threads by task context
    and answers with a task rather than with the turn itself.
    """
    methods = engine.spec.classMethods
    published = {method.name: method for method in methods}

    if override is not None:
        chosen = published.get(override)
        if chosen is None:
            raise AgentNotTriggerableError(
                f"Agent runtime '{name}' publishes no method named '{override}'. "
                f"It publishes: {sorted(published) or 'nothing'}"
            )
        if chosen.api_mode == A2A_API_MODE:
            raise AgentNotTriggerableError(
                f"Agent runtime '{name}' serves every A2A method through one endpoint, so "
                f"'{override}' selects nothing. Remove classMethod."
            )
        if not chosen.accepts_a_message():
            raise AgentNotTriggerableError(
                f"Method '{override}' on agent runtime '{name}' takes no message. Name one that "
                "does, or remove classMethod to let the engine's own methods choose."
            )
        return chosen

    for method in methods:
        if method.api_mode == A2A_API_MODE:
            return method

    # The engine's own ordering decides between equals: several methods can take a message and be
    # served by the same endpoint, and nothing in the payload ranks them. `classMethod` is how a
    # caller overrides that.
    carriers = [method for method in methods if method.accepts_a_message()]
    if carriers:
        return carriers[0]

    raise AgentNotTriggerableError(
        f"Agent runtime '{name}' publishes no method a message can be sent through. "
        f"It publishes: {sorted(published) or 'nothing'}. Name one with classMethod if it "
        "accepts a message under another name."
    )


def _endpoint_for(method: PublishedMethod) -> str:
    if method.api_mode == A2A_API_MODE:
        return A2A_MESSAGE_SEND_ENDPOINT
    if method.api_mode in STREAMING_API_MODES:
        return STREAM_QUERY_ENDPOINT
    return QUERY_ENDPOINT


async def _require_session(
    name: str, session_id: str, user_id: str, token: str
) -> None:
    """A send naming a session the user cannot address answers 200 and lands nowhere the run can
    see, so the pair is proved before the message goes anywhere."""
    try:
        session = await read_session(
            name, SESSION_READ_METHOD, session_id, user_id, token
        )
    except httpx.HTTPStatusError as error:
        raise AgentRuntimeError.from_response(
            error.response,
            f"Could not read session {session_id} on agent runtime '{name}'",
        ) from error
    except (httpx.HTTPError, json.JSONDecodeError) as error:
        raise AgentRuntimeError(
            f"Could not read session {session_id} on agent runtime '{name}': {error}"
        ) from error

    if not session.get("id"):
        raise SessionNotFoundError(
            f"Agent runtime '{name}' holds no session {session_id} for user {user_id}. A session "
            "is addressed by both together, so check the pair."
        )


def _answer(body: Any) -> str | None:
    """What the agent said, where the response carries it in the shape this API documents.

    `:query` answers with the method's return value under `output`. `:streamQuery` answers with an
    arbitrary body whose contents are documented nowhere, so anything else is reported as a send
    rather than claimed as an answer.
    """
    if not isinstance(body, dict):
        return None
    output = body.get("output")
    if output is None:
        return None
    text = output if isinstance(output, str) else json.dumps(output)
    return text[:MAX_AGENT_TEXT_CHARS]


class SendAgentMessageExecutor(AbstractGCPExecutor):
    ACTION_NAME = "send_agent_message"

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        # Turns within a conversation are ordered, so runs carrying a session run in sequence. This
        # runs outside the code that reports failures, so anything unusable reads as None.
        session_id = run.execution_properties.get("sessionId")
        return session_id if isinstance(session_id, str) else None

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

        token = await access_token()

        try:
            engine = AgentRuntimeEngine.model_validate(await read_engine(name, token))
        except ValidationError as error:
            raise AgentRuntimeError(
                f"Agent runtime '{name}' answered its own read with a shape this action cannot "
                f"read: {error}"
            ) from error
        except httpx.HTTPStatusError as error:
            raise AgentRuntimeError.from_response(
                error.response, f"Could not read agent runtime '{name}'"
            ) from error
        except httpx.HTTPError as error:
            raise AgentRuntimeError(
                f"Could not reach agent runtime '{name}': {error}"
            ) from error
        except json.JSONDecodeError as error:
            raise AgentRuntimeError(
                f"Agent runtime '{name}' answered its own read with a body that is not JSON"
            ) from error

        method = _select_method(engine, name, inputs.classMethod)
        endpoint = _endpoint_for(method)
        timeout = inputs.timeoutSeconds or AGENT_TURN_TIMEOUT

        # Only the non-A2A transports address a user at all, so this stays unset on an A2A send.
        user_id: str | None = None

        if endpoint == A2A_MESSAGE_SEND_ENDPOINT:
            # Neither input reaches an A2A send, so a supplied one is refused rather than dropped:
            # a run that quietly disregards what it was asked for is worse than one that stops.
            supplied = [
                field
                for field, value in (
                    ("sessionId", inputs.sessionId),
                    ("userId", inputs.userId),
                )
                if value
            ]
            if supplied:
                raise SessionNotSupportedError(
                    f"Agent runtime '{name}' is reached over A2A, which threads a conversation by "
                    f"task context rather than by session, so {' and '.join(supplied)} cannot be "
                    "used. Remove them."
                )
            payload: dict[str, Any] = {
                "message": {
                    "role": "ROLE_USER",
                    "messageId": str(uuid4()),
                    "content": [{"text": inputs.message}],
                }
            }
            via = "A2A"
        else:
            user_id = inputs.userId or run.id
            if inputs.sessionId:
                if engine.publishes(SESSION_READ_METHOD):
                    await _require_session(name, inputs.sessionId, user_id, token)
                else:
                    logger.info(
                        f"Agent runtime {name} publishes no {SESSION_READ_METHOD}, so session "
                        f"{inputs.sessionId} is sent on unchecked"
                    )
            method_input: dict[str, Any] = {
                "message": inputs.message,
                "user_id": user_id,
            }
            if inputs.sessionId:
                method_input["session_id"] = inputs.sessionId
            payload = {"classMethod": method.name, "input": method_input}
            via = method.name

        try:
            body = await send_message(name, endpoint, payload, token, timeout)
        except httpx.HTTPStatusError as error:
            raise AgentRuntimeError.from_response(
                error.response, f"Could not send a message to agent runtime '{name}'"
            ) from error
        except (
            httpx.ConnectError,
            httpx.ConnectTimeout,
            httpx.PoolTimeout,
        ) as error:
            # No connection was established, so the agent was never reached.
            raise AgentRuntimeError(
                f"Could not reach agent runtime '{name}' to send a message: {error}"
            ) from error
        except (httpx.ReadTimeout, httpx.ReadError) as error:
            # The request was written in full and only the response was lost. For these endpoints
            # the request is the invocation, so the agent has the message and the run reports what
            # it knows rather than sending the caller to resend.
            logger.warning(
                f"The response from agent runtime {name} via {via} was not read, so only the send "
                f"itself is reported: {error}"
            )
            body = None
        except httpx.HTTPError as error:
            # Written in part, or lost before that, so whether the agent has the message is open.
            raise SendAgentMessageIndeterminateError(
                f"The send to agent runtime '{name}' via {via} was cut off before it answered, so "
                "whether the message arrived is unknown. Check the agent before resending."
            ) from error

        # A 2xx means accepted, not acted on, and a failure can arrive inside one.
        reported = error_message(body)
        if reported:
            raise AgentRuntimeError(
                f"Agent runtime '{name}' answered the message with an error: {reported}"
            )

        logger.info(f"Sent a message to agent runtime {name} via {via}")

        task = (body or {}).get("task") if isinstance(body, dict) else None
        task_id = task.get("id") if isinstance(task, dict) else None
        # An A2A conversation threads by task context, which is why a session input is refused on
        # that transport. The context only ever arrives here, so it is handed on.
        context_id = task.get("contextId") if isinstance(task, dict) else None
        answer = _answer(body)

        # Published as data rather than named in the message alone, so a later step can read the
        # task back or continue the conversation without a person copying an id out of a log.
        # Only a workflow node carries output; an action run has no such field.
        if isinstance(run, WorkflowNodeRun):
            run.output = {
                key: value
                for key, value in (
                    ("agentRuntime", name),
                    ("transport", via),
                    ("taskId", task_id),
                    ("contextId", context_id),
                    ("sessionId", inputs.sessionId),
                    # What the message was sent as, which defaults to the run id and is otherwise
                    # unknowable: a session is addressed by user and session together, so a step
                    # that closes this conversation needs both.
                    ("userId", user_id),
                )
                if value
            }

        summary = (
            f"The agent on {name} answered via {via}"
            if answer
            else f"Message sent to {name} via {via}"
        )
        if inputs.sessionId:
            summary = f"{summary}, session {inputs.sessionId}"
        if task_id:
            state = (task or {}).get("status", {}).get("state")
            summary = f"{summary}, task {task_id}"
            if state:
                summary = f"{summary} ({state})"
        if answer:
            summary = f"{summary}: {answer}"

        await ocean.port_client.report_run_completed(
            run,
            success=True,
            message=summary,
            status_label=ANSWERED_STATUS_LABEL if answer else SENT_STATUS_LABEL,
        )
