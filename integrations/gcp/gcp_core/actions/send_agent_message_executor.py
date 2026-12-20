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

# `spec.agentFramework` decides this name; any other is reached through `classMethod`.
SESSION_READ_METHOD = "get_session"

SENDING_STATUS_LABEL = "Sending message"
SENT_STATUS_LABEL = "Message sent"
ANSWERED_STATUS_LABEL = "Agent answered"


def _select_method(
    engine: AgentRuntimeEngine, name: str, override: str | None
) -> PublishedMethod:
    """The engine's own methods decide the transport, chosen before anything is sent.

    A2A is preferred where published: it answers with a task rather than with the turn itself.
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

    # Nothing in the payload ranks methods that are equally able, so the engine's order decides
    # and `classMethod` overrides it.
    carriers = [method for method in methods if method.accepts_a_message()]
    if carriers:
        return carriers[0]

    raise AgentNotTriggerableError(
        f"Agent runtime '{name}' publishes no method that declares a message parameter. "
        f"It publishes: {sorted(published) or 'nothing'}."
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
    """A send naming a session the user cannot address answers 200 and lands nowhere, so the
    pair is proved first."""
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
    """What the agent said, where the response carries it under `output`.

    `:streamQuery` answers with an arbitrary body, so anything else is reported as a send rather
    than claimed as an answer.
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
        # Runs carrying one conversation run in sequence: a session on the other transports, a
        # task context on A2A. Outside the code that reports failures, so anything unusable reads
        # as None.
        for field in ("sessionId", "contextId"):
            value = run.execution_properties.get(field)
            if isinstance(value, str):
                return value
        return None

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

        # Only the non-A2A transports address a user.
        user_id: str | None = None

        if endpoint == A2A_MESSAGE_SEND_ENDPOINT:
            # Neither input reaches an A2A send, so a supplied one is refused, not dropped.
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
            message: dict[str, Any] = {
                "role": "ROLE_USER",
                "messageId": str(uuid4()),
                "content": [{"text": inputs.message}],
            }
            if inputs.contextId:
                message["contextId"] = inputs.contextId
            payload: dict[str, Any] = {"message": message}
            via = "A2A"
        else:
            if inputs.contextId:
                raise SessionNotSupportedError(
                    f"Agent runtime '{name}' is not reached over A2A, so it threads a conversation "
                    "by session rather than by task context and contextId cannot be used. Remove "
                    "it, or pass sessionId and userId instead."
                )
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
        except TimeoutError as error:
            # The whole-turn bound wraps connect, the pool wait and the write as well as the read,
            # and `timeoutSeconds` can be shorter than the connect bound, so which phase it fired
            # in is not knowable. It cannot claim the agent has the message.
            raise SendAgentMessageIndeterminateError(
                f"The send to agent runtime '{name}' via {via} outlasted its bound, so whether "
                "the message arrived is unknown. Check the agent before resending."
            ) from error
        except (httpx.ReadTimeout, httpx.ReadError) as error:
            # Written in full, and the request is the invocation, so the agent has the message.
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

        # A failure can arrive inside a 2xx. Measured inert on A2A, whose failures arrive as 4xx,
        # and load-bearing on `:streamQuery`, whose body Google documents nowhere.
        reported = error_message(body)
        if reported:
            raise AgentRuntimeError(
                f"Agent runtime '{name}' answered the message with an error: {reported}"
            )

        logger.info(f"Sent a message to agent runtime {name} via {via}")

        task = (body or {}).get("task") if isinstance(body, dict) else None
        task_id = task.get("id") if isinstance(task, dict) else None
        context_id = (
            task.get("contextId") if isinstance(task, dict) else None
        ) or inputs.contextId
        answer = _answer(body)

        # Published so a later step can read the task back or continue the conversation. Only a
        # workflow node carries output.
        if isinstance(run, WorkflowNodeRun):
            run.output = {
                key: value
                for key, value in (
                    ("agentRuntime", name),
                    ("transport", via),
                    ("taskId", task_id),
                    ("contextId", context_id),
                    ("sessionId", inputs.sessionId),
                    # Defaults to the run id, and nothing else reveals it.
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
