import json
import re
from typing import Annotated, Any, Self

from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from pydantic import (
    AliasChoices,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from gcp_core.actions.exceptions import error_message

# An agent's answer has no size limit and Port stores it in the run.
MAX_REPLY_IN_MESSAGE = 2000
MAX_REPLY_IN_LOG = 10_000
MAX_REPLY_IN_OUTPUT = 50_000

# How an engine says a method answers. Taken from live engines; the discovery document types
# classMethods as a free-form array and names none of these.
A2A_API_MODE = "a2a_extension"
UNARY_API_MODE = ""
STREAMING_API_MODES = frozenset({"stream", "async_stream"})
KNOWN_API_MODES = frozenset({UNARY_API_MODE, A2A_API_MODE}) | STREAMING_API_MODES

# The location segment is interpolated into the request host, and the ids into the request path.
RESOURCE_NAME_PATTERN = re.compile(
    r"^projects/[a-z0-9-]+/locations/[a-z0-9-]+/reasoningEngines/[a-z0-9-]+$"
)
TASK_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")
SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")

# A run holds one of the pod's action workers until it ends. Chosen rather than derived.
MAX_TIMEOUT_SECONDS = 3600


def cap(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n[reply cut at {limit} of {len(text)} characters]"


# Port sends null, or an empty string, for an optional input nobody filled in.
OptionalStr = Annotated[
    str | None, BeforeValidator(lambda value: None if value == "" else value)
]


def _default_when_none(default: bool) -> BeforeValidator:
    return BeforeValidator(lambda value: default if value is None else value)


class PublishedMethod(BaseModel):
    """One method an engine publishes, which is what decides how a message reaches it."""

    model_config = ConfigDict(extra="ignore")

    name: str
    api_mode: str = ""
    parameters: dict[str, Any] | None = None

    def accepts_a_message(self) -> bool:
        """A method is not obliged to take a `message`: `streaming_agent_run_with_events` takes a
        single `request_json` instead."""
        return self.declares("message")

    def publishes(self, parameter: str) -> bool:
        """`declares` lets an unnamed parameter through for the API to judge, which is right for
        one the caller asked for and wrong for one this action would add on its own."""
        return self.parameters is not None and self.declares(parameter)

    def declares(self, parameter: str) -> bool:
        """A method that publishes its parameters is taken at its word, since the API answers a
        keyword it does not declare with a 400 naming it. A schema may carry its names under
        `required` alone, with `properties` empty, so both are read. A method that publishes no
        parameters at all has said nothing about them, whether it came from a list or stood in for
        an engine that published none, so it is refused nothing here and the API has the last word.
        """
        if self.parameters is None:
            return True
        properties = self.parameters.get("properties") or {}
        required = self.parameters.get("required") or []
        return parameter in properties or parameter in required


# Google's SDK registers this method for every ADK agent, including one deployed without a list of
# its methods.
ADK_FRAMEWORK = "google-adk"
ADK_METHOD = PublishedMethod(
    name="async_stream_query",
    api_mode="async_stream",
    parameters={"required": ["message", "user_id", "session_id"]},
)


class EngineSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    agentFramework: str | None = None

    # Absent on some deployments, which is not the same as publishing nothing.
    classMethods: list[PublishedMethod] | None = None


class AgentRuntimeEngine(BaseModel):
    """What this action reads out of an engine. Parsed rather than indexed, so a payload missing
    what the transport is chosen from fails as a reported reason instead of a key error.
    """

    model_config = ConfigDict(extra="ignore")

    spec: EngineSpec = Field(default_factory=EngineSpec)


class TextPart(BaseModel):
    """One part of what was said. A model's reasoning is marked by `thought` in an ADK event and by
    `adk_thought` in the metadata of an A2A part, and is not part of the answer."""

    model_config = ConfigDict(extra="ignore")

    text: str | None = None
    thought: bool | None = None
    metadata: dict[str, Any] | None = None

    def said(self) -> str:
        if self.thought or (self.metadata or {}).get("adk_thought"):
            return ""
        return self.text or ""


def _joined(parts: list[TextPart]) -> str:
    return " ".join(said for part in parts if (said := part.said()))


class TaskMessage(BaseModel):
    """`parts` is the published spelling; `content` is what the send takes, so both are read."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    role: str | None = None
    contextId: str | None = None
    content: list[TextPart] = Field(
        default_factory=list, validation_alias=AliasChoices("parts", "content")
    )

    def said(self) -> str:
        """A new task carries the caller's own prompt here, which is not an answer."""
        return "" if self.role == "ROLE_USER" else _joined(self.content)


class TaskStatus(BaseModel):
    model_config = ConfigDict(extra="ignore")

    state: str | None = None
    message: TaskMessage | None = None


class Artifact(BaseModel):
    model_config = ConfigDict(extra="ignore")

    parts: list[TextPart] = Field(default_factory=list)


FAILED_TASK_STATES = frozenset(
    {
        "TASK_STATE_FAILED",
        "TASK_STATE_REJECTED",
        "TASK_STATE_CANCELED",
        "TASK_STATE_CANCELLED",
    }
)
WAITING_TASK_STATES = frozenset(
    {"TASK_STATE_INPUT_REQUIRED", "TASK_STATE_AUTH_REQUIRED"}
)
# States after which reading the task again would not change the outcome.
FINAL_TASK_STATES = (
    frozenset({"TASK_STATE_COMPLETED"}) | FAILED_TASK_STATES | WAITING_TASK_STATES
)


class AgentTask(BaseModel):
    """A task as the A2A endpoints answer with it, on the send that opens it and on the read that
    checks it later."""

    model_config = ConfigDict(extra="ignore")

    id: str | None = None
    contextId: str | None = None
    status: TaskStatus = Field(default_factory=TaskStatus)
    artifacts: list[Artifact] = Field(default_factory=list)

    def said(self) -> str:
        """A finished task answers in its artifacts; a question or a failure in its status."""
        texts = [_joined(artifact.parts) for artifact in self.artifacts]
        if self.status.message:
            texts.append(self.status.message.said())
        return "\n".join(text for text in texts if text)


class AgentSession(BaseModel):
    """A session as `sessions.get` and the operation that creates one answer with it. It carries no
    `id`: the last segment of `name` is the id the caller passed."""

    model_config = ConfigDict(extra="ignore")

    name: str | None = None
    userId: str | None = None

    @property
    def session_id(self) -> str:
        return self.name.rsplit("/", 1)[-1] if self.name else ""


class EventContent(BaseModel):
    model_config = ConfigDict(extra="ignore")

    parts: list[TextPart] = Field(default_factory=list)


class SessionEvent(BaseModel):
    """One turn in a session, as the events listing answers with it."""

    model_config = ConfigDict(extra="ignore")

    author: str
    timestamp: str
    content: EventContent | None = None
    errorMessage: str | None = None

    def said(self) -> str:
        return _joined(self.content.parts) if self.content else ""


class ConversationTurn(BaseModel):
    """One turn as this action reports it, which is not the shape the listing answers with."""

    author: str
    timestamp: str
    text: str

    @classmethod
    def from_event(cls, event: dict[str, Any]) -> "ConversationTurn":
        turn = SessionEvent.model_validate(event)
        said = turn.said()
        if turn.errorMessage:
            said = f"{said} [{turn.errorMessage}]" if said else f"[{turn.errorMessage}]"
        return cls(
            author=turn.author,
            timestamp=turn.timestamp,
            text=cap(said, MAX_REPLY_IN_MESSAGE),
        )


def _stream_event_text(line: str, event: Any) -> str:
    """An ADK event carries the answer in its content. Any other agent streams what it likes, so
    its line is the answer as it stands."""
    if not isinstance(event, dict):
        return event if isinstance(event, str) else line
    content = event.get("content")
    if isinstance(content, dict) and "parts" in content:
        return _joined(EventContent.model_validate(content).parts)
    return "" if "invocation_id" in event else line


def _stream_event_error(event: Any) -> str | None:
    """A failed turn ends the stream with an error, inside a 200."""
    if isinstance(event, dict) and event.get("error_code"):
        return str(event.get("error_message") or event["error_code"])
    return error_message(event)


class QueryAnswer(BaseModel):
    """What `:query` answers with. A method may return any JSON."""

    model_config = ConfigDict(extra="ignore")

    output: Any = None


class SendAnswer(BaseModel):
    """What an A2A send answers with: a task to follow, or a message that is the whole answer."""

    model_config = ConfigDict(extra="ignore")

    task: AgentTask | None = None
    message: TaskMessage | None = None


class AgentReply(BaseModel):
    """What came back from an agent, whichever endpoint it was reached through."""

    text: str = ""
    error: str | None = None
    state: str | None = None
    taskId: str | None = None
    contextId: str | None = None

    @property
    def ended(self) -> bool:
        return self.taskId is None or self.state in FINAL_TASK_STATES

    @classmethod
    def from_stream(cls, body: str) -> Self:
        texts: list[str] = []
        event: Any = None
        for line in filter(None, map(str.strip, body.splitlines())):
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                event = line
            texts.append(_stream_event_text(line, event))
        error = _stream_event_error(event)
        if error:
            texts.pop()
        return cls(
            text="\n".join(text for text in texts if text),
            error=f"answered with an error: {error}" if error else None,
        )

    @classmethod
    def from_query(cls, body: str) -> Self:
        answered = json.loads(body)
        error = error_message(answered)
        if error:
            return cls(error=f"answered with an error: {error}")
        output = QueryAnswer.model_validate(answered).output
        if output is None:
            return cls()
        return cls(text=output if isinstance(output, str) else json.dumps(output))

    @classmethod
    def from_message_send(cls, body: str) -> Self:
        answered = json.loads(body)
        error = error_message(answered)
        if error:
            return cls(error=f"answered with an error: {error}")
        sent = SendAnswer.model_validate(answered)
        if sent.task:
            return cls.from_task(sent.task)
        message = sent.message or TaskMessage()
        return cls(text=message.said(), contextId=message.contextId)

    @classmethod
    def from_task(cls, body: Any) -> Self:
        task = AgentTask.model_validate(body)
        state, text = task.status.state, task.said()
        error = None
        if state in FAILED_TASK_STATES:
            error = f"ended the task as {state}" + (f": {text}" if text else "")
        return cls(
            text=text,
            error=error,
            state=state,
            taskId=task.id,
            contextId=task.contextId,
        )


class AbstractAgentRuntimeInput(AbstractActionInput):
    """The agent every session action names, validated once where it is interpolated."""

    model_config = ConfigDict(strict=True)

    agentRuntime: str = Field(min_length=1)

    @field_validator("agentRuntime")
    @classmethod
    def validate_resource_name(cls, value: str) -> str:
        if not RESOURCE_NAME_PATTERN.fullmatch(value):
            raise ValueError(
                "agentRuntime must be an Agent Runtime resource name, "
                "projects/{project}/locations/{location}/reasoningEngines/{engine}"
            )
        return value


class AbstractSessionInput(AbstractAgentRuntimeInput):
    """A session named by an action. It addresses a URL segment, so a path separator in it would
    reach a different resource."""

    sessionId: OptionalStr = None

    @field_validator("sessionId")
    @classmethod
    def validate_session_id(cls, value: str | None) -> str | None:
        if value is not None and not SESSION_ID_PATTERN.fullmatch(value):
            raise ValueError("sessionId must be a session id, with no path separators")
        return value


class TriggerAgentInputs(AbstractSessionInput):
    prompt: str = Field(min_length=1)
    userId: OptionalStr = None
    contextId: OptionalStr = None
    taskId: OptionalStr = None
    classMethod: OptionalStr = None
    apiMode: OptionalStr = None
    timeoutSeconds: float | None = Field(default=None, ge=1, le=MAX_TIMEOUT_SECONDS)
    reportCompletion: Annotated[bool, _default_when_none(True)] = True
    includeConversation: Annotated[bool, _default_when_none(False)] = False

    @field_validator("apiMode")
    @classmethod
    def validate_api_mode(cls, value: str | None) -> str | None:
        if value is not None and value not in STREAMING_API_MODES:
            raise ValueError(
                f"apiMode must be one of {sorted(STREAMING_API_MODES)}, or left unset for an "
                "agent whose method answers in one piece"
            )
        return value

    @model_validator(mode="after")
    def require_method_for_api_mode(self) -> Self:
        if self.apiMode and not self.classMethod:
            raise ValueError("classMethod is required when apiMode is given")
        return self


class AgentTaskInputs(AbstractAgentRuntimeInput):
    """A task named by an action, read or cancelled. It addresses a URL segment, so a path
    separator in it would reach a different resource."""

    taskId: str = Field(min_length=1)

    @field_validator("taskId")
    @classmethod
    def validate_task_id(cls, value: str) -> str:
        if not TASK_ID_PATTERN.fullmatch(value):
            raise ValueError("taskId must be a task id, with no path separators")
        return value


class DeleteAgentSessionInputs(AbstractSessionInput):
    sessionId: str = Field(min_length=1)
