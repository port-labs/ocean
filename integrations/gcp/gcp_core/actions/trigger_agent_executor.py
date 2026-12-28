import asyncio
from collections.abc import Coroutine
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
    A2A_POST_QUOTA,
    AGENT_TURN_TIMEOUT,
    DEFAULT_EVENT_COUNT,
    QUERY_ENDPOINT,
    QUERY_QUOTA,
    STREAM_QUERY_ENDPOINT,
    TASK_FIND_SECONDS,
    count_call,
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
    STREAMING_API_MODES,
    UNARY_API_MODE,
    A2AProtocol,
    AgentReply,
    AgentRuntimeEngine,
    PublishedMethod,
    TriggerAgentInputs,
)
from gcp_core.actions.utils import access_token

SENDING_STATUS_LABEL = "Sending prompt"

TASK_POLL_SECONDS = 10

MAX_FAILED_CHECKS = 3

MAX_WAITING_RUNS = 10


def _select_method(
    engine: AgentRuntimeEngine, name: str, override: str | None, api_mode: str | None
) -> PublishedMethod:
    """Choose how to reach the agent from the methods it publishes, preferring A2A."""
    methods = engine.spec.classMethods
    if methods is None:
        if override is None and engine.spec.agentFramework == ADK_FRAMEWORK:
            return ADK_METHOD
        if override is None:
            raise AgentNotTriggerableError(
                f"Agent runtime '{name}' publishes no method list, so classMethod is required"
            )
        return PublishedMethod(name=override, api_mode=api_mode or "")
    if api_mode is not None:
        raise AgentNotTriggerableError(
            "apiMode is only supported for agents that publish no method list"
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
                "classMethod is not supported for agents reached over A2A"
            )
        if not chosen.accepts_a_message():
            raise AgentNotTriggerableError(
                f"Method '{override}' on agent runtime '{name}' takes no message"
            )
        return chosen

    for method in methods:
        if method.api_mode == A2A_API_MODE:
            return method

    carriers = [method for method in methods if method.accepts_a_message()]
    for method in carriers:
        if method.api_mode == "async_stream":
            return method
    if carriers:
        return carriers[0]

    raise AgentNotTriggerableError(
        f"Agent runtime '{name}' publishes no method that takes a message. "
        f"It publishes: {sorted(published)}"
    )


def _endpoint_for(method: PublishedMethod, name: str) -> str:
    if method.api_mode in STREAMING_API_MODES:
        return STREAM_QUERY_ENDPOINT
    if method.api_mode == UNARY_API_MODE:
        return QUERY_ENDPOINT
    raise AgentNotTriggerableError(
        f"Method '{method.name}' on agent runtime '{name}' uses api_mode "
        f"'{method.api_mode}', which is not supported"
    )


async def _session_owner(
    name: str, session_id: str, user_id: str | None, token: str
) -> str:
    """Get the user a session belongs to, refusing a different one without naming the owner."""
    held_by = (await read_session(name, session_id, token)).userId
    if not held_by:
        raise AgentRuntimeError(
            f"Session {session_id} on agent runtime '{name}' has no user, so it cannot be continued"
        )
    if user_id and held_by != user_id:
        raise SessionNotFoundError(
            f"Session {session_id} on agent runtime '{name}' does not belong to user {user_id!r}"
        )
    return held_by


def _a2a_payload(
    inputs: TriggerAgentInputs, name: str, a2a: A2AProtocol
) -> dict[str, Any]:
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
            f"{' and '.join(supplied)} cannot be used with an agent reached over A2A"
        )
    message: dict[str, Any] = {
        "role": "ROLE_USER",
        "messageId": str(uuid4()),
        a2a.parts_field: [{"text": inputs.prompt}],
    }
    if inputs.contextId:
        message["contextId"] = inputs.contextId
    if inputs.taskId:
        message["taskId"] = inputs.taskId
    return {"message": message, "configuration": a2a.configuration}


def _check_session_inputs(
    inputs: TriggerAgentInputs, method: PublishedMethod, name: str
) -> None:
    if inputs.contextId or inputs.taskId:
        raise SessionNotSupportedError(
            "contextId and taskId can only be used with an agent reached over A2A"
        )
    for field, given, parameter in (
        ("sessionId", inputs.sessionId, "session_id"),
        ("userId", inputs.userId, "user_id"),
    ):
        if given and not method.declares(parameter):
            raise SessionNotSupportedError(
                f"Method '{method.name}' on agent runtime '{name}' does not take {field}"
            )


def _read_reply(endpoint: str, body: str, name: str, via: str) -> AgentReply:
    if endpoint == STREAM_QUERY_ENDPOINT and not body.strip():
        raise AgentRuntimeError(f"Agent runtime '{name}' returned an empty response")
    parse = (
        AgentReply.from_stream
        if endpoint == STREAM_QUERY_ENDPOINT
        else AgentReply.from_query
    )
    return parse_answer(
        lambda: parse(body), f"Agent runtime '{name}' answered the prompt via {via}"
    )


async def _wait_for_task(
    name: str, sent: AgentReply, task_id: str, deadline: float, a2a: A2AProtocol
) -> tuple[AgentReply, str]:
    """Check a task until it ends or time runs out, keeping it when a check fails."""
    latest = sent
    failure: ActionExecutionError | None = None
    failed = 0
    stopped = "its time ran out"
    try:
        async with asyncio.timeout_at(deadline):
            while not latest.ended:
                try:
                    latest = await read_task(name, task_id, await access_token(), a2a)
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
    FAILED_STATUS_LABEL = "Trigger failed"
    QUOTAS = (A2A_POST_QUOTA, QUERY_QUOTA)

    def __init__(self) -> None:
        self._waiting: dict[str, asyncio.Task[None]] = {}

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        for field in ("sessionId", "contextId"):
            value = run.execution_properties.get(field)
            if value and isinstance(value, str):
                return value
        return None

    async def _execute(self, run: IntegrationRun) -> None:
        inputs = TriggerAgentInputs.from_execution_properties(run.execution_properties)
        name = inputs.agentRuntime
        key = await self._get_partition_key(run) or run.id
        if earlier := self._waiting.get(key):
            await asyncio.wait([earlier])
        await self._log(
            run, f"Sending a prompt to agent runtime {name}", SENDING_STATUS_LABEL
        )

        token = await access_token()
        engine = await read_engine(name, token)
        method = _select_method(engine, name, inputs.classMethod, inputs.apiMode)
        timeout = inputs.timeoutSeconds or AGENT_TURN_TIMEOUT

        if method.api_mode == A2A_API_MODE:
            await count_call(name, A2A_POST_QUOTA)
            turn = self._trigger_a2a(run, inputs, engine.a2a, token, timeout)
        else:
            endpoint = _endpoint_for(method, name)
            await count_call(name, QUERY_QUOTA)
            turn = self._trigger_method(run, inputs, method, endpoint, token, timeout)

        if len(self._waiting) >= MAX_WAITING_RUNS:
            await turn
            return
        task = asyncio.create_task(self._finish(run, turn))
        self._waiting[key] = task
        task.add_done_callback(lambda _: self._waiting.pop(key))

    async def _finish(
        self, run: IntegrationRun, turn: Coroutine[Any, Any, None]
    ) -> None:
        """Take one turn in the background and report its failure."""
        try:
            await turn
            return
        except ActionExecutionError as error:
            message = str(error)
            label = error.status_label or self.FAILED_STATUS_LABEL
        except Exception as error:
            logger.exception("Error executing run", error=str(error))
            message = f"Failed to execute run: {error}"
            label = self.FAILED_STATUS_LABEL
        await ocean.port_client.report_run_completed(
            run, success=False, message=message, status_label=label
        )

    async def _trigger_a2a(
        self,
        run: IntegrationRun,
        inputs: TriggerAgentInputs,
        a2a: A2AProtocol,
        token: str,
        timeout: float,
    ) -> None:
        name = inputs.agentRuntime
        payload = _a2a_payload(inputs, name, a2a)
        output: dict[str, Any] = {"agentRuntime": name, "transport": "A2A"}
        if inputs.contextId:
            output["contextId"] = inputs.contextId
        self._publish(run, output)

        async def send() -> tuple[str, float]:
            try:
                return await send_message(
                    name,
                    f"{a2a.path}/message:send",
                    payload,
                    token,
                    timeout,
                    "A2A",
                    names_task=inputs.taskId is not None,
                    headers=a2a.headers,
                )
            except TaskNotFoundError:
                await count_call(name, A2A_POST_QUOTA)
                raise

        body, deadline = await (until_found(send) if inputs.taskId else send())
        reply = parse_answer(
            lambda: AgentReply.from_message_send(body),
            f"Agent runtime '{name}' answered the prompt via A2A",
        )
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
            reply, stopped = await _wait_for_task(
                name, reply, reply.taskId, deadline, a2a
            )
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
        conversation: dict[str, Any] = {
            "turnCount": len(turns),
            "turns": [turn.model_dump() for turn in turns],
        }
        if not complete:
            conversation["turnsTruncated"] = True
        return conversation
