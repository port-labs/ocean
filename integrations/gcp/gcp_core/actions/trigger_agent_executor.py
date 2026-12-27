import asyncio
from collections.abc import Awaitable
from typing import Any
from uuid import uuid4

from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun
from port_ocean.exceptions.execution_manager import ActionExecutionError

from gcp_core.actions.abstract_executor import (
    TASK_RUNNING_STATUS_LABEL,
    AbstractGCPExecutor,
)
from gcp_core.actions.agent_runtime import (
    A2A_MESSAGE_SEND_ENDPOINT,
    A2A_POST_QUOTA,
    AGENT_TURN_TIMEOUT,
    DEFAULT_EVENT_COUNT,
    QUERY_ENDPOINT,
    QUERY_QUOTA,
    STREAM_QUERY_ENDPOINT,
    TASK_FIND_SECONDS,
    open_session,
    parse_answer,
    read_conversation,
    read_engine,
    read_session,
    read_task,
    send_message,
    until_found,
)
from gcp_core.actions.exceptions import (
    AgentGoneError,
    AgentNotTriggerableError,
    AgentRuntimeError,
    SessionNotFoundError,
    SessionNotSupportedError,
    TaskNotFoundError,
)
from gcp_core.actions.models import (
    A2A_API_MODE,
    ADK_FRAMEWORK,
    ADK_METHOD,
    KNOWN_API_MODES,
    STREAMING_API_MODES,
    UNARY_API_MODE,
    AgentReply,
    AgentRuntimeEngine,
    PublishedMethod,
    TriggerAgentInputs,
)
from gcp_core.actions.utils import access_token

SENDING_STATUS_LABEL = "Sending prompt"

TASK_POLL_SECONDS = 10

MAX_FAILED_CHECKS = 3


def _select_method(
    engine: AgentRuntimeEngine, name: str, override: str | None, api_mode: str | None
) -> PublishedMethod:
    """The engine's own methods decide the transport, chosen before anything is sent.

    A2A is preferred where published: it answers with a task rather than with the turn itself.
    """
    methods = engine.spec.classMethods
    if methods is None:
        if override is None and engine.spec.agentFramework == ADK_FRAMEWORK:
            return ADK_METHOD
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

    # `stream_query` answers a failed turn with nothing at all where `async_stream_query` names the
    # failure. Nothing else ranks equally able methods, so the engine's order decides the rest.
    carriers = [method for method in methods if method.accepts_a_message()]
    for method in carriers:
        if method.api_mode == "async_stream":
            return method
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


async def _session_owner(
    name: str, session_id: str, user_id: str | None, token: str
) -> str:
    """Who the session belongs to. A send under any other user answers 200 and lands nowhere, so
    one that was named has to match. The owner is never put in a message: whoever is told would be
    able to address the session as them.
    """
    held_by = (await read_session(name, session_id, token)).userId
    if not held_by:
        raise AgentRuntimeError(
            f"Agent runtime '{name}' answered session {session_id} without the user it belongs "
            f"to, so a prompt cannot be sent in it"
        )
    if user_id and held_by != user_id:
        raise SessionNotFoundError(
            f"Session {session_id} on agent runtime '{name}' does not belong to user "
            f"{user_id!r}. Leave userId out to continue it as its own user."
        )
    return held_by


def _a2a_payload(inputs: TriggerAgentInputs, name: str) -> dict[str, Any]:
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
        "content": [{"text": inputs.prompt}],
    }
    if inputs.contextId:
        message["contextId"] = inputs.contextId
    if inputs.taskId:
        message["taskId"] = inputs.taskId
    # Left out, newer A2A servers hold the request open until the agent is done.
    return {"message": message, "configuration": {"blocking": False}}


def _check_session_inputs(
    inputs: TriggerAgentInputs, method: PublishedMethod, name: str
) -> None:
    if inputs.contextId or inputs.taskId:
        raise SessionNotSupportedError(
            f"Agent runtime '{name}' is not reached over A2A, so it threads a conversation "
            "by session rather than by task context, and contextId and taskId cannot be used. "
            "Remove them, or pass sessionId instead."
        )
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


def _read_reply(endpoint: str, body: str, name: str, via: str) -> AgentReply:
    if endpoint == STREAM_QUERY_ENDPOINT and not body.strip():
        raise AgentRuntimeError(
            f"Agent runtime '{name}' answered the prompt via {via} with no bytes at all, which "
            f"is how a turn the agent itself failed answers. An async_stream method reports "
            f"such a failure rather than swallowing it; name one with classMethod."
        )
    if endpoint == STREAM_QUERY_ENDPOINT:
        parse = AgentReply.from_stream
    elif endpoint == A2A_MESSAGE_SEND_ENDPOINT:
        parse = AgentReply.from_message_send
    else:
        parse = AgentReply.from_query
    return parse_answer(
        lambda: parse(body), f"Agent runtime '{name}' answered the prompt via {via}"
    )


async def _wait_for_task(
    name: str, sent: AgentReply, task_id: str, deadline: float
) -> tuple[AgentReply, str]:
    """Check a task until it ends, asks something, or time runs out. Answers with its latest state
    and, for a task that has not ended, why the wait did.

    The agent has the prompt by now, so a check that fails says nothing about its work and is not
    raised, unless it says the agent is gone. An agent that keeps its tasks in memory answers most
    checks from a copy that never saw the task, so a check that does not find it is repeated
    sooner, and is not counted as failed.
    """
    latest = sent
    failure: ActionExecutionError | None = None
    failed = 0
    stopped = "its time ran out"
    try:
        async with asyncio.timeout_at(deadline):
            while not latest.ended:
                try:
                    # Read on every check, because a wait can outlast one token.
                    latest = await read_task(name, task_id, await access_token())
                    failure, failed = None, 0
                except TaskNotFoundError as error:
                    failure = error
                    logger.debug(f"{error}. Checking again")
                    await asyncio.sleep(TASK_FIND_SECONDS)
                    continue
                except AgentGoneError:
                    raise
                except ActionExecutionError as error:
                    failure, failed = error, failed + 1
                    logger.warning(f"Check {failed} of a running task failed: {error}")
                    if failed == MAX_FAILED_CHECKS:
                        stopped = f"{failed} checks in a row failed"
                        break
                if not latest.ended:
                    await asyncio.sleep(TASK_POLL_SECONDS)
    except TimeoutError:
        pass
    return latest, f"{stopped}. The last check: {failure}" if failure else stopped


class TriggerAgentExecutor(AbstractGCPExecutor):
    """Send a prompt to an agent, wait for it, and report what it answered."""

    ACTION_NAME = "trigger_agent"
    # Which one applies depends on the agent, which is not read until the run starts.
    QUOTAS = (A2A_POST_QUOTA, QUERY_QUOTA)

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        # One conversation at a time: a session on the other transports, a task context on A2A.
        for field in ("sessionId", "contextId"):
            value = run.execution_properties.get(field)
            if value and isinstance(value, str):
                return value
        return None

    async def execute(self, run: IntegrationRun) -> None:
        inputs = TriggerAgentInputs.from_execution_properties(run.execution_properties)
        name = inputs.agentRuntime
        await self._log(
            run, f"Sending a prompt to agent runtime {name}", SENDING_STATUS_LABEL
        )

        token = await access_token()
        method = _select_method(
            await read_engine(name, token), name, inputs.classMethod, inputs.apiMode
        )
        endpoint = _endpoint_for(method, name)
        timeout = inputs.timeoutSeconds or AGENT_TURN_TIMEOUT

        if endpoint == A2A_MESSAGE_SEND_ENDPOINT:
            await self._trigger_a2a(run, inputs, token, timeout)
        else:
            await self._trigger_method(run, inputs, method, endpoint, token, timeout)

    async def _log(
        self, run: IntegrationRun, message: str, status_label: str | None = None
    ) -> None:
        await ocean.port_client.post_run_log(
            run, message, status_label=status_label, should_raise=False
        )

    async def _trigger_a2a(
        self,
        run: IntegrationRun,
        inputs: TriggerAgentInputs,
        token: str,
        timeout: float,
    ) -> None:
        name = inputs.agentRuntime
        payload = _a2a_payload(inputs, name)
        output: dict[str, Any] = {"agentRuntime": name, "transport": "A2A"}
        if inputs.contextId:
            output["contextId"] = inputs.contextId
        self._publish(run, output)

        def send() -> Awaitable[tuple[str, float]]:
            return send_message(
                name,
                A2A_MESSAGE_SEND_ENDPOINT,
                payload,
                token,
                timeout,
                "A2A",
                names_task=inputs.taskId is not None,
            )

        # Only an answer to a task is repeated: an agent refuses one whose task it does not hold
        # before it runs, where a new prompt sent twice would run twice.
        body, deadline = await (until_found(send) if inputs.taskId else send())
        reply = _read_reply(A2A_MESSAGE_SEND_ENDPOINT, body, name, "A2A")
        logger.info(f"Agent runtime {name} took a prompt over A2A as {reply.state}")

        unfinished = "The run did not wait for it to end."
        if inputs.reportCompletion and reply.taskId and not reply.ended:
            output |= {"taskId": reply.taskId, "state": reply.state}
            if reply.contextId:
                output["contextId"] = reply.contextId
            self._publish(run, output)
            await self._log(
                run,
                f"Agent runtime {name} is working on the prompt (taskId: {reply.taskId}, "
                f"contextId: {output.get('contextId')})",
                TASK_RUNNING_STATUS_LABEL,
            )
            reply, stopped = await _wait_for_task(name, reply, reply.taskId, deadline)
            unfinished = f"The run stopped waiting for it because {stopped}."
        await self._report_reply(
            run,
            reply,
            output,
            f"{unfinished} Run get_agent_task with this taskId to check it.",
        )

    async def _trigger_method(
        self,
        run: IntegrationRun,
        inputs: TriggerAgentInputs,
        method: PublishedMethod,
        endpoint: str,
        token: str,
        timeout: float,
    ) -> None:
        name = inputs.agentRuntime
        _check_session_inputs(inputs, method, name)

        output: dict[str, Any] = {"agentRuntime": name, "transport": method.name}
        user_id = inputs.userId or run.id
        session_id = inputs.sessionId
        if session_id:
            user_id = await _session_owner(name, session_id, inputs.userId, token)
        elif method.publishes("session_id"):
            session_id = await open_session(name, user_id, token)
            await self._log(run, f"Opened session {session_id} on agent runtime {name}")

        method_input: dict[str, Any] = {"message": inputs.prompt}
        if method.publishes("user_id") or (
            method.declares("user_id") and (session_id or inputs.userId)
        ):
            method_input["user_id"] = user_id
            if inputs.userId or not inputs.sessionId:
                output["userId"] = user_id
        via = method.name
        if session_id:
            method_input["session_id"] = output["sessionId"] = session_id
            via = f"{method.name} in session {session_id}"
        self._publish(run, output)

        body, _ = await send_message(
            name,
            endpoint,
            {"classMethod": method.name, "input": method_input},
            token,
            timeout,
            via,
        )
        logger.info(f"Agent runtime {name} answered a prompt via {via}")
        reply = _read_reply(endpoint, body, name, via)

        # Only a workflow run has an output to publish it in.
        if (
            inputs.includeConversation
            and not reply.error
            and isinstance(run, WorkflowNodeRun)
        ):
            output |= await self._conversation(run, name, session_id)
        await self._report_reply(run, reply, output, unfinished="")

    async def _conversation(
        self, run: IntegrationRun, name: str, session_id: str | None
    ) -> dict[str, Any]:
        if not session_id:
            logger.warning(
                f"Sent a prompt to agent runtime {name} without a session, so there is no "
                "conversation to read"
            )
            return {}
        try:
            turns, complete = await read_conversation(
                name, session_id, DEFAULT_EVENT_COUNT, await access_token()
            )
        except (ActionExecutionError, TimeoutError) as error:
            reason = str(error) or type(error).__name__
            logger.warning(
                f"Could not read the conversation in session {session_id} on agent runtime "
                f"{name}: {reason}"
            )
            await self._log(
                run,
                f"The agent answered, but the conversation could not be read: {reason}",
            )
            return {}
        # Both published even when the conversation is empty, so a step branching on whether
        # anything was said can read either.
        conversation: dict[str, Any] = {
            "turnCount": len(turns),
            "turns": [turn.model_dump() for turn in turns],
        }
        if not complete:
            conversation["turnsTruncated"] = True
        return conversation
