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
    A2A_API_MODE,
    KNOWN_API_MODES,
    UNARY_API_MODE,
    STREAMING_API_MODES,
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
    AgentTaskFailedError,
    NEVER_SENT,
    SendAgentMessageIndeterminateError,
    SessionNotFoundError,
    SessionNotSupportedError,
    error_message,
)
from gcp_core.actions.models import (
    AgentSession,
    AgentTask,
    AgentRuntimeEngine,
    PublishedMethod,
    SendAgentMessageInputs,
)
from gcp_core.actions.utils import MAX_AGENT_TEXT_CHARS, access_token

SENDING_STATUS_LABEL = "Sending message"
SENT_STATUS_LABEL = "Message sent"
ANSWERED_STATUS_LABEL = "Agent answered"


def _select_method(
    engine: AgentRuntimeEngine, name: str, override: str | None, api_mode: str | None
) -> PublishedMethod:
    """The engine's own methods decide the transport, chosen before anything is sent.

    A2A is preferred where published: it answers with a task rather than with the turn itself.
    """
    methods = engine.spec.classMethods
    if methods is None:
        if override is None:
            raise AgentNotTriggerableError(
                f"Agent runtime '{name}' does not carry classMethods on its spec, so no method "
                "can be chosen for it. Name one with classMethod; naming one the agent does not "
                "have is answered with the names it does."
            )
        return PublishedMethod(name=override, api_mode=api_mode or "")
    if api_mode is not None:
        raise AgentNotTriggerableError(
            f"Agent runtime '{name}' declares how each of its methods answers, so apiMode would "
            "contradict it. Remove apiMode."
        )
    published = {method.name: method for method in methods}

    if override is not None:
        chosen = published.get(override)
        if chosen is None:
            raise AgentNotTriggerableError(
                f"Agent runtime '{name}' publishes no method named '{override}'. "
                f"It publishes: {sorted(published)}"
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

    # Nothing ranks equally able methods, so the engine's order decides.
    carriers = [method for method in methods if method.accepts_a_message()]
    if carriers:
        return carriers[0]

    raise AgentNotTriggerableError(
        f"Agent runtime '{name}' publishes no method that declares a message parameter. "
        f"It publishes: {sorted(published)}."
    )


def _endpoint_for(method: PublishedMethod, name: str) -> str:
    if method.api_mode == A2A_API_MODE:
        return A2A_MESSAGE_SEND_ENDPOINT
    if method.api_mode in STREAMING_API_MODES:
        return STREAM_QUERY_ENDPOINT
    if method.api_mode == UNARY_API_MODE:
        return QUERY_ENDPOINT
    raise AgentNotTriggerableError(
        f"Method '{method.name}' on agent runtime '{name}' publishes api_mode "
        f"'{method.api_mode}', which this action does not know how to reach. Name a method whose "
        f"mode is one of {', '.join(sorted(KNOWN_API_MODES - {UNARY_API_MODE}))}, or publishes "
        f"no mode at all."
    )


async def _require_session(
    name: str, session_id: str, user_id: str, token: str
) -> None:
    """A send naming a session the user cannot address answers 200 and lands nowhere."""
    try:
        session = await read_session(name, session_id, token)
    except httpx.HTTPStatusError as error:
        raise AgentRuntimeError.from_response(
            error.response,
            f"Could not read session {session_id} on agent runtime '{name}'",
        ) from error
    except (httpx.HTTPError, json.JSONDecodeError) as error:
        raise AgentRuntimeError(
            f"Could not read session {session_id} on agent runtime '{name}': {error}"
        ) from error

    try:
        held_by = AgentSession.model_validate(session).userId
    except ValidationError as error:
        raise AgentRuntimeError(
            f"Agent runtime '{name}' answered session {session_id} with a shape this action "
            f"cannot read: {error}"
        ) from error
    if held_by != user_id:
        raise SessionNotFoundError(
            f"Session {session_id} on agent runtime '{name}' belongs to user {held_by!r}, not "
            f"{user_id!r}. A send under the wrong user lands nowhere."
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
        # One conversation at a time: a session on the other transports, a task context on A2A.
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

        method = _select_method(engine, name, inputs.classMethod, inputs.apiMode)
        endpoint = _endpoint_for(method, name)
        timeout = inputs.timeoutSeconds or AGENT_TURN_TIMEOUT

        user_id: str | None = None

        if endpoint == A2A_MESSAGE_SEND_ENDPOINT:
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
            for given, parameter in (
                (inputs.sessionId, "session_id"),
                (inputs.userId, "user_id"),
            ):
                if given and not method.declares(parameter):
                    raise SessionNotSupportedError(
                        f"Method '{method.name}' on agent runtime '{name}' declares no "
                        f"'{parameter}', so the API would refuse the send rather than apply it. "
                        f"Name a method that takes one, or drop the input."
                    )
            if inputs.sessionId:
                await _require_session(name, inputs.sessionId, user_id, token)

            method_input: dict[str, Any] = {"message": inputs.message}
            if method.declares("user_id"):
                method_input["user_id"] = user_id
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
        except NEVER_SENT as error:
            raise AgentRuntimeError(
                f"Could not reach agent runtime '{name}' to send a message: {error}"
            ) from error
        except TimeoutError as error:
            raise SendAgentMessageIndeterminateError(
                f"The send to agent runtime '{name}' via {via} outlasted its bound, so whether "
                "the message arrived is unknown. Check the agent before resending."
            ) from error
        except httpx.HTTPError as error:
            raise SendAgentMessageIndeterminateError(
                f"The send to agent runtime '{name}' via {via} was cut off before it answered, so "
                "whether the message arrived is unknown. Check the agent before resending."
            ) from error

        # A failure can arrive inside a 2xx, which `:streamQuery` does and A2A does not.
        reported = error_message(body)
        if reported:
            raise AgentRuntimeError(
                f"Agent runtime '{name}' answered the message with an error: {reported}"
            )

        logger.info(f"Sent a message to agent runtime {name} via {via}")

        raw_task = (body or {}).get("task") if isinstance(body, dict) else None
        try:
            task = (
                AgentTask.model_validate(raw_task)
                if isinstance(raw_task, dict)
                else None
            )
        except ValidationError as error:
            raise AgentRuntimeError(
                f"Agent runtime '{name}' answered the message with a task this action cannot "
                f"read: {error}"
            ) from error
        if task and task.failed():
            said = task.said()
            raise AgentTaskFailedError(
                f"Agent runtime '{name}' took the message and ended the task as {task.state}"
                + (f": {said}" if said else "")
            )

        task_id = task.id if task else None
        context_id = (task.contextId if task else None) or inputs.contextId
        answer = _answer(body)

        # Published so a later step can read the task back or continue the conversation.
        if isinstance(run, WorkflowNodeRun):
            run.output = {
                key: value
                for key, value in (
                    ("agentRuntime", name),
                    ("transport", via),
                    ("taskId", task_id),
                    ("contextId", context_id),
                    ("sessionId", inputs.sessionId),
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
            state = task.state if task else None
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
