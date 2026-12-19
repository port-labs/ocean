import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from typing import Any, Self, TypeVar
from uuid import uuid4

import httpx
from google.auth import exceptions as auth_exceptions
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.models import IntegrationRun
from pydantic import ConfigDict, Field, field_validator, model_validator

from gcp_core.actions.abstract_executor import AbstractGCPExecutor
from gcp_core.actions.exceptions import (
    AccessTokenError,
    AgentNotTriggerableError,
    AgentTaskFailedError,
    AgentTaskTimedOutError,
    MissingAccessTokenError,
    SendAgentMessageError,
    SendAgentMessageIndeterminateError,
    SessionNotFoundError,
    SessionNotSupportedError,
    WaitNotSupportedError,
    error_message,
)
from gcp_core.actions.agent_runtime import (
    RESOURCE_NAME_PATTERN,
    SESSION_ID_PATTERN,
    create_session,
    delete_session,
    read_engine,
    read_session,
    read_session_events,
    read_task,
    send_message,
)
from gcp_core.utils import cloud_platform_token

A2A_API_MODE = "a2a_extension"
STREAMING_API_MODES = frozenset({"stream", "async_stream"})

A2A_MESSAGE_SEND_ENDPOINT = "/a2a/v1/message:send"
STREAM_QUERY_ENDPOINT = ":streamQuery"

# What an engine deployed with google-adk publishes. `spec.agentFramework` decides these names
# rather than the platform, so an agent built any other way is reached through `classMethod`.
MESSAGE_METHOD_PREFERENCE = ("stream_query", "async_stream_query")
SESSION_CREATE_METHOD = "create_session"
SESSION_READ_METHOD = "get_session"
SESSION_DELETE_METHOD = "delete_session"

# Every event names its author, which is the agent's own name for anything it said.
USER_AUTHOR = "user"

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

    @field_validator("sessionId")
    @classmethod
    def validate_session_id(cls, value: str | None) -> str | None:
        if value is not None and not SESSION_ID_PATTERN.match(value):
            raise ValueError("sessionId must be a session id, with no path separators")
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

    def to_class_method_body(
        self, class_method: str, user_id: str, session_id: str | None
    ) -> dict[str, Any]:
        method_input: dict[str, Any] = {"message": self.message, "user_id": user_id}
        if session_id:
            method_input["session_id"] = session_id
        return {"classMethod": class_method, "input": method_input}


# A read that cannot succeed on a later attempt: retrying it only spends the poll budget.
PERMANENT_READ_STATUSES = frozenset({401, 403, 404})

T = TypeVar("T")


async def _access_token() -> str:
    """Fetched per call rather than held: `AccessToken` caches it and refreshes it on expiry, and a
    wait can outlive the token it started with.

    Every credential failure is typed here rather than at the call sites, so none of them reports a
    stack trace to whoever triggered the run.
    """
    try:
        token = await cloud_platform_token.get()
    except auth_exceptions.GoogleAuthError as error:
        raise AccessTokenError(
            f"The integration's Google credentials could not be read: {error}"
        ) from error
    if not token:
        raise MissingAccessTokenError(
            "The integration's credentials returned no Google access token"
        )
    return token


def _accepts_a_message(method: dict[str, Any]) -> bool:
    """Every method publishes its own parameter schema, and a streaming one is not obliged to take
    a `message`: `streaming_agent_run_with_events` takes a single `request_json` instead.
    """
    properties = (method.get("parameters") or {}).get("properties") or {}
    return "message" in properties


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
        # Only a streaming method can be named: an engine's A2A methods are all served by the one
        # endpoint, so naming one would be accepted and then play no part in where the message
        # goes, and the remaining modes are served by an endpoint taking different arguments.
        if chosen["api_mode"] not in STREAMING_API_MODES or not _accepts_a_message(
            chosen
        ):
            raise AgentNotTriggerableError(
                f"Method '{override}' on agent runtime '{name}' is not one a message can be sent "
                "through. Name a streaming method that takes a message, or remove classMethod to "
                "let the engine's own methods choose."
            )
        return chosen

    for method in methods:
        if method["api_mode"] == A2A_API_MODE:
            return method

    # `api_mode` says which methods stream and the schema says which take a message; the
    # preference list only orders the ones an ADK engine publishes.
    streaming = [
        m
        for m in methods
        if m["api_mode"] in STREAMING_API_MODES and _accepts_a_message(m)
    ]
    for preferred in MESSAGE_METHOD_PREFERENCE:
        for method in streaming:
            if method["name"] == preferred:
                return method
    if streaming:
        chosen = streaming[0]
        logger.info(
            f"Agent runtime {name} publishes no method this action knows by name, "
            f"so {chosen['name']} was chosen from the ones that take a message"
        )
        return chosen

    raise AgentNotTriggerableError(
        f"Agent runtime '{name}' publishes no method a message can be sent through. "
        f"It publishes: {sorted(published) or 'nothing'}. Name one with classMethod if it "
        "accepts a message under another name."
    )


def _task_state(task: dict[str, Any]) -> str | None:
    return task.get("status", {}).get("state")


def _task_text(task: dict[str, Any]) -> str:
    """Whatever the agent said about the task, which is where a failure explains itself. Optional:
    every reading carries a state, only some carry a message."""
    content = task.get("status", {}).get("message", {}).get("content", [])
    texts = [part["text"] for part in content if isinstance(part.get("text"), str)]
    joined = " ".join(texts)
    return joined[:MAX_AGENT_TEXT_CHARS] if joined else ""


async def _read_or_retry(
    read: Callable[[str], Awaitable[T]], subject: str, attempt: int
) -> T | None:
    """One reading, or `None` when the reading failed in a way a later attempt could survive.

    What is being waited on is unaffected by our inability to read it, so a transient error costs
    this attempt rather than the whole wait. A refusal or a missing resource is raised instead:
    retrying cannot change it, and spending the budget would report it as the agent timing out.

    The credential is read inside the attempt, so a transient failure refreshing it is retried
    like any other, as the integration's resync retries it.
    """
    try:
        return await read(await _access_token())
    except httpx.HTTPStatusError as error:
        if error.response.status_code in PERMANENT_READ_STATUSES:
            raise SendAgentMessageError.from_response(
                error.response, f"Could not read {subject}"
            ) from error
        logger.warning(f"Failed to read {subject} (attempt {attempt}): {error}")
        return None
    except (
        httpx.HTTPError,
        json.JSONDecodeError,
        # A credential that failed to build or refresh, where escaping would lose the outcome of a
        # message already sent. One that yields no token is permanent and escapes instead.
        AccessTokenError,
    ) as error:
        logger.warning(f"Failed to read {subject} (attempt {attempt}): {error}")
        return None


async def _wait_for_task(name: str, task_id: str) -> dict[str, Any]:
    """Polls until the task settles. A state this does not recognise is never read as settled, so
    an unexpected one times out rather than passing for success."""
    last_state = "unread"
    started = time.monotonic()
    for attempt in range(1, MAX_POLL_ATTEMPTS + 1):
        task = await _read_or_retry(
            lambda token: read_task(name, task_id, token),
            f"task {task_id} on agent runtime '{name}'",
            attempt,
        )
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
        f"{int(time.monotonic() - started)}s; it last read {last_state}"
    )


def _publishes(engine: dict[str, Any], class_method: str) -> bool:
    return any(
        method["name"] == class_method
        for method in engine["spec"].get("classMethods", [])
    )


async def _open_session(name: str, user_id: str, token: str) -> str:
    """A streaming send answers with nothing at all, not even the session the engine opened for
    itself, so one is opened here for the reply to be read back from."""
    try:
        session_id = await create_session(name, SESSION_CREATE_METHOD, user_id, token)
    except httpx.HTTPStatusError as error:
        raise SendAgentMessageError.from_response(
            error.response, f"Could not open a session on agent runtime '{name}'"
        ) from error
    except (httpx.HTTPError, json.JSONDecodeError) as error:
        raise SendAgentMessageError(
            f"Could not open a session on agent runtime '{name}': {error}"
        ) from error

    if not session_id:
        raise SendAgentMessageError(
            f"Agent runtime '{name}' answered '{SESSION_CREATE_METHOD}' with no session id"
        )
    return session_id


async def _discard_session(name: str, session_id: str, user_id: str) -> None:
    """Best effort: the message was sent and whatever came back is already reported, so failing to
    tidy up must not fail the run."""
    try:
        await delete_session(
            name, SESSION_DELETE_METHOD, session_id, user_id, await _access_token()
        )
    except (
        Exception
    ) as error:  # noqa: BLE001 - nothing here may fail a delivered message
        logger.warning(
            f"Could not delete session {session_id} on agent runtime {name}, which will expire "
            f"on the engine's own schedule: {error}"
        )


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
        raise SendAgentMessageError.from_response(
            error.response,
            f"Could not read session {session_id} on agent runtime '{name}'",
        ) from error
    except (httpx.HTTPError, json.JSONDecodeError) as error:
        raise SendAgentMessageError(
            f"Could not read session {session_id} on agent runtime '{name}': {error}"
        ) from error

    if not session.get("id"):
        raise SessionNotFoundError(
            f"Agent runtime '{name}' holds no session {session_id} for user {user_id}. A session "
            "is addressed by both together, so check the pair."
        )


async def _newest_event(name: str, session_id: str, token: str) -> str | None:
    """When the session already holds a conversation, the wait starts after its newest event
    rather than reading an older turn as this message's reply."""
    try:
        held = await read_session_events(name, session_id, token, None, page_size=1)
    except httpx.HTTPStatusError as error:
        raise SendAgentMessageError.from_response(
            error.response,
            f"Could not read session {session_id} on agent runtime '{name}'",
        ) from error
    except (httpx.HTTPError, json.JSONDecodeError) as error:
        raise SendAgentMessageError(
            f"Could not read session {session_id} on agent runtime '{name}': {error}"
        ) from error

    return held[0].get("timestamp") if held else None


def _event_text(event: dict[str, Any]) -> str:
    """Whatever the agent said in this event. Optional: an event may carry an error instead, or
    actions with no words at all."""
    parts = event.get("content", {}).get("parts", [])
    texts = [part["text"] for part in parts if isinstance(part.get("text"), str)]
    joined = " ".join(texts)
    return joined[:MAX_AGENT_TEXT_CHARS] if joined else ""


def _event_error(event: dict[str, Any]) -> str | None:
    """An event reports its own failure beside the content, rather than through a state."""
    message = event.get("errorMessage")
    code = event.get("errorCode")
    if message or code:
        return str(message or code)
    return None


def _finished_turn(events: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The agent's own event that ends the turn, or `None` while the turn is still arriving.

    A turn is a stream of events of its own: text before a tool call, the call, its response, more
    text. Only `turnComplete` marks the model's response as complete, so nothing else is read as
    the end of one - an event carrying text is as likely to be the agent thinking aloud. An event
    reporting an error ends the turn too, since nothing further is coming.

    The cost is stated rather than hidden: a runtime that never sets `turnComplete` makes a wait
    run to its timeout, which is a run that reports nothing rather than the wrong thing.
    """
    for event in events:
        if event.get("author") == USER_AUTHOR:
            continue
        if _event_error(event):
            return event
        metadata = event.get("eventMetadata") or {}
        # `interrupted` says the model stopped generating, so nothing further is coming either.
        if metadata.get("turnComplete") or metadata.get("interrupted"):
            return event
    return None


async def _wait_for_turn(
    name: str, session_id: str, after: str | None
) -> dict[str, Any]:
    """Polls the session until the agent's reply lands.

    An agent that fails to answer appends nothing, so there is no failed reading to settle on and
    a silent agent is reported as a timeout.
    """
    started = time.monotonic()
    for attempt in range(1, MAX_POLL_ATTEMPTS + 1):
        events = await _read_or_retry(
            lambda token: read_session_events(name, session_id, token, after),
            f"session {session_id} on agent runtime '{name}'",
            attempt,
        )
        if events:
            finished = _finished_turn(events)
            if finished is not None:
                logger.info(
                    f"Session {session_id} on agent runtime {name} carried a reply "
                    f"after {attempt} poll(s)"
                )
                return finished
        if attempt < MAX_POLL_ATTEMPTS:
            await asyncio.sleep(POLL_INTERVAL_SECONDS)

    raise AgentTaskTimedOutError(
        f"Timed out waiting for a reply in session {session_id} on agent runtime '{name}' after "
        f"{int(time.monotonic() - started)}s. An agent that cannot answer records nothing, so the "
        "message may still have been received."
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

    task = (body or {}).get("task") or {}
    task_id = task.get("id")
    if task_id:
        summary = f"{summary}, task {task_id}"
        state = _task_state(task)
        if state:
            summary = f"{summary} ({state})"
    return summary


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

        token = await _access_token()

        try:
            engine = await read_engine(name, token)
        except httpx.HTTPStatusError as error:
            raise SendAgentMessageError.from_response(
                error.response, f"Could not read agent runtime '{name}'"
            ) from error
        except httpx.HTTPError as error:
            raise SendAgentMessageError(
                f"Could not reach agent runtime '{name}': {error}"
            ) from error
        except json.JSONDecodeError as error:
            raise SendAgentMessageError(
                f"Agent runtime '{name}' answered its own read with a body that is not JSON"
            ) from error

        method = _select_method(engine, name, inputs.classMethod)
        is_a2a = method["api_mode"] == A2A_API_MODE
        # The session this run reads a reply from, set only where there is one to read.
        watched: str | None = None
        after: str | None = None
        # A session opened here under a user id no later run can present, so nothing can continue
        # it and it is dropped when the run ends. One the caller can address is left alone.
        throwaway: tuple[str, str] | None = None

        if is_a2a:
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
            endpoint = A2A_MESSAGE_SEND_ENDPOINT
            payload = inputs.to_a2a_body()
            via = "A2A"
            send_timeout = A2A_SEND_TIMEOUT
        else:
            user_id = inputs.userId or run.id
            if inputs.sessionId and _publishes(engine, SESSION_READ_METHOD):
                await _require_session(name, inputs.sessionId, user_id, token)
            if inputs.waitForCompletion:
                # Settled before the send: an agent with nowhere to record its reply must not be
                # given the message and then told the run cannot report what it did with it.
                if inputs.sessionId:
                    watched = inputs.sessionId
                elif _publishes(engine, SESSION_CREATE_METHOD):
                    watched = await _open_session(name, user_id, token)
                    if inputs.userId is None and _publishes(
                        engine, SESSION_DELETE_METHOD
                    ):
                        throwaway = (watched, user_id)
                else:
                    raise WaitNotSupportedError(
                        f"Agent runtime '{name}' publishes no '{SESSION_CREATE_METHOD}', so a "
                        "reply has nowhere to be read from. Unset waitForCompletion, or pass a "
                        "sessionId it already holds."
                    )
            endpoint = STREAM_QUERY_ENDPOINT
            payload = inputs.to_class_method_body(
                method["name"], user_id, watched or inputs.sessionId
            )
            via = method["name"]
            send_timeout = STREAM_SEND_TIMEOUT

        try:
            if watched is not None:
                # Read before the send: the events collection answers to a permission of its own,
                # and finding that out afterwards would leave the agent invoked with no way to
                # report what it did. Inside this block, so a session opened above is dropped if
                # the read is what fails.
                after = await _newest_event(name, watched, token)

            try:
                body = await send_message(name, endpoint, payload, token, send_timeout)
            except httpx.HTTPStatusError as error:
                raise SendAgentMessageError.from_response(
                    error.response,
                    f"Could not send a message to agent runtime '{name}'",
                ) from error
            except (
                httpx.ConnectError,
                httpx.ConnectTimeout,
                httpx.PoolTimeout,
            ) as error:
                # No connection was established, so the agent was never reached.
                raise SendAgentMessageError(
                    f"Could not reach agent runtime '{name}' to send a message: {error}"
                ) from error
            except httpx.HTTPError as error:
                # The connection was made and then lost or timed out, so the message may well have
                # arrived. Where a session is being watched the outcome is still readable from it,
                # and only a send with nowhere to read from is reported as unknown.
                if watched is None:
                    raise SendAgentMessageIndeterminateError(
                        f"The send to agent runtime '{name}' via {via} was cut off before it "
                        "answered, so whether the message arrived is unknown. Check the agent "
                        "before resending."
                    ) from error
                logger.warning(
                    f"The send to agent runtime {name} via {via} was cut off before it answered, "
                    f"so its outcome is read from session {watched} instead: {error}"
                )
                body = None

            # A 2xx means accepted, not arrived. Before the wait branch, so a refused send reports
            # itself rather than a transport that carries no task.
            reported = error_message(body)
            if reported:
                raise SendAgentMessageError(
                    f"Agent runtime '{name}' answered the message with an error: {reported}"
                )
            # `:streamQuery` answers with `GoogleApiHttpBody`, so a success body is under no
            # obligation to be an object. Anything else carries no task and no session.
            if not isinstance(body, dict):
                body = None

            logger.info(f"Sent a message to agent runtime {name} via {via}")

            if not inputs.waitForCompletion:
                await ocean.port_client.report_run_completed(
                    run,
                    success=True,
                    message=_delivery_summary(
                        name, via, watched or inputs.sessionId, body
                    ),
                    status_label=SENT_STATUS_LABEL,
                )
                return

            if watched is not None:
                await ocean.port_client.post_run_log(
                    run,
                    f"Waiting for a reply in session {watched} on agent runtime {name}",
                    status_label=WAITING_STATUS_LABEL,
                    should_raise=False,
                )

                reply = await _wait_for_turn(name, watched, after)
                failed = _event_error(reply)
                if failed:
                    raise AgentTaskFailedError(
                        f"The agent on '{name}' failed to answer in session {watched}: {failed}"
                    )
                if (reply.get("eventMetadata") or {}).get("interrupted"):
                    raise AgentTaskFailedError(
                        f"The agent on '{name}' was interrupted while answering in session {watched}"
                    )

                said = _event_text(reply)
                await ocean.port_client.report_run_completed(
                    run,
                    success=True,
                    message=f"The agent on {name} answered in session {watched}"
                    + (f": {said}" if said else ""),
                    status_label=COMPLETED_STATUS_LABEL,
                )
                return

            task = (body or {}).get("task")
            task_id = task.get("id") if task else None
            if not task_id:
                raise SendAgentMessageIndeterminateError(
                    f"Agent runtime '{name}' accepted the message over A2A but answered with no task, "
                    "so its outcome cannot be reported. Check the agent before resending."
                )

            await ocean.port_client.post_run_log(
                run,
                f"Waiting for task {task_id} on agent runtime {name}",
                status_label=WAITING_STATUS_LABEL,
                should_raise=False,
            )

            settled = await _wait_for_task(name, task_id)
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
        finally:
            if throwaway is not None:
                await _discard_session(name, *throwaway)
