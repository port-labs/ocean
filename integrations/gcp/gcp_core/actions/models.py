import json
import re
from dataclasses import dataclass, field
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

MAX_REPLY_IN_MESSAGE = 2000
MAX_REPLY_IN_LOG = 10_000
MAX_REPLY_IN_OUTPUT = 50_000

A2A_API_MODE = "a2a_extension"
UNARY_API_MODE = ""
STREAMING_API_MODES = frozenset({"stream", "async_stream"})

A2A_REST_BINDING = "HTTP+JSON"
A2A_VERSION_1_0 = "1.0"

RESOURCE_NAME_PATTERN = re.compile(
    r"^projects/[a-z0-9-]+/locations/[a-z0-9-]+/reasoningEngines/[a-z0-9-]+$"
)
TASK_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")
SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")

MAX_TIMEOUT_SECONDS = 3600


def cap(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n[reply cut at {limit} of {len(text)} characters]"


OptionalStr = Annotated[
    str | None, BeforeValidator(lambda value: None if value == "" else value)
]


def _default_when_none(default: bool) -> BeforeValidator:
    return BeforeValidator(lambda value: default if value is None else value)


class PublishedMethod(BaseModel):
    """One method an agent publishes, which decides how a prompt reaches it."""

    model_config = ConfigDict(extra="ignore")

    name: str
    api_mode: str = ""
    parameters: dict[str, Any] | None = None

    def accepts_a_message(self) -> bool:
        return self.declares("message")

    def publishes(self, parameter: str) -> bool:
        """Whether the method lists the parameter itself."""
        return self.parameters is not None and self.declares(parameter)

    def declares(self, parameter: str) -> bool:
        """Whether the method takes the parameter, or lists none and leaves it to the API."""
        if self.parameters is None:
            return True
        properties = self.parameters.get("properties") or {}
        required = self.parameters.get("required") or []
        return parameter in properties or parameter in required


ADK_FRAMEWORK = "google-adk"
ADK_METHOD = PublishedMethod(
    name="async_stream_query",
    api_mode="async_stream",
    parameters={"required": ["message", "user_id", "session_id"]},
)


@dataclass(frozen=True)
class A2AProtocol:
    """How one version of A2A is addressed and how it spells a prompt."""

    path: str
    parts_field: str
    configuration: dict[str, Any]
    headers: dict[str, str] = field(default_factory=dict)


A2A_0_3 = A2AProtocol(
    path="/a2a/v1", parts_field="content", configuration={"blocking": False}
)
A2A_1_0 = A2AProtocol(
    path="/a2a",
    parts_field="parts",
    configuration={"returnImmediately": True},
    headers={"A2A-Version": A2A_VERSION_1_0},
)


class AgentInterface(BaseModel):
    model_config = ConfigDict(extra="ignore")

    protocolBinding: str | None = None
    protocolVersion: str | None = None


class AgentCard(BaseModel):
    """The parts of an A2A agent card these actions read."""

    model_config = ConfigDict(extra="ignore")

    supportedInterfaces: list[AgentInterface] | None = None


class EngineSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    agentFramework: str | None = None

    classMethods: list[PublishedMethod] | None = None

    agentCard: AgentCard | None = None


class AgentRuntimeEngine(BaseModel):
    """The parts of an agent runtime these actions read."""

    model_config = ConfigDict(extra="ignore")

    spec: EngineSpec = Field(default_factory=EngineSpec)

    @property
    def a2a(self) -> A2AProtocol:
        """The A2A version the agent's card lists, or the older one when it lists none."""
        card = self.spec.agentCard or AgentCard()
        for interface in card.supportedInterfaces or []:
            if (interface.protocolBinding, interface.protocolVersion) == (
                A2A_REST_BINDING,
                A2A_VERSION_1_0,
            ):
                return A2A_1_0
        return A2A_0_3


class TextPart(BaseModel):
    """One part of what was said, which may be the model's reasoning."""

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
    """A message on a task, under either spelling of its parts."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    role: str | None = None
    contextId: str | None = None
    content: list[TextPart] = Field(
        default_factory=list, validation_alias=AliasChoices("parts", "content")
    )

    def said(self) -> str:
        """Read the text, leaving out the caller's own prompt."""
        return "" if self.role == "ROLE_USER" else _joined(self.content)


class TaskStatus(BaseModel):
    model_config = ConfigDict(extra="ignore")

    state: str | None = None
    message: TaskMessage | None = None


class Artifact(BaseModel):
    model_config = ConfigDict(extra="ignore")

    parts: list[TextPart] = Field(default_factory=list)


CANCELLED_TASK_STATES = frozenset({"TASK_STATE_CANCELED", "TASK_STATE_CANCELLED"})
FAILED_TASK_STATES = (
    frozenset({"TASK_STATE_FAILED", "TASK_STATE_REJECTED"}) | CANCELLED_TASK_STATES
)
WAITING_TASK_STATES = frozenset(
    {"TASK_STATE_INPUT_REQUIRED", "TASK_STATE_AUTH_REQUIRED"}
)
FINAL_TASK_STATES = (
    frozenset({"TASK_STATE_COMPLETED"}) | FAILED_TASK_STATES | WAITING_TASK_STATES
)


class AgentTask(BaseModel):
    """A task as the A2A endpoints answer with it."""

    model_config = ConfigDict(extra="ignore")

    id: str | None = None
    contextId: str | None = None
    status: TaskStatus = Field(default_factory=TaskStatus)
    artifacts: list[Artifact] = Field(default_factory=list)

    def said(self) -> str:
        """Read the text of the artifacts and the status."""
        texts = [_joined(artifact.parts) for artifact in self.artifacts]
        if self.status.message:
            texts.append(self.status.message.said())
        return "\n".join(text for text in texts if text)


class AgentSession(BaseModel):
    """A session, whose id is the last segment of its name."""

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
    """One turn in a session, as these actions report it."""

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
    """Read the text of an ADK event, or take any other agent's line as it is."""
    if not isinstance(event, dict):
        return event if isinstance(event, str) else line
    content = event.get("content")
    if isinstance(content, dict) and "parts" in content:
        return _joined(EventContent.model_validate(content).parts)
    return "" if "invocation_id" in event else line


def _stream_event_error(event: Any) -> str | None:
    """Read the error a failed turn ends its stream with."""
    if isinstance(event, dict) and event.get("error_code"):
        return str(event.get("error_message") or event["error_code"])
    return error_message(event)


class QueryAnswer(BaseModel):
    """What `:query` answers with."""

    model_config = ConfigDict(extra="ignore")

    output: Any = None


class SendAnswer(BaseModel):
    """What an A2A send answers with, either a task or a message."""

    model_config = ConfigDict(extra="ignore")

    task: AgentTask | None = None
    message: TaskMessage | None = None


class AgentReply(BaseModel):
    """What an agent answered, whichever endpoint it was reached through."""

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
    """The agent every action names."""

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
    """A session named by an action."""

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
            raise ValueError(f"apiMode must be one of {sorted(STREAMING_API_MODES)}")
        return value

    @model_validator(mode="after")
    def require_method_for_api_mode(self) -> Self:
        if self.apiMode and not self.classMethod:
            raise ValueError("classMethod is required when apiMode is given")
        return self


class AgentTaskInputs(AbstractAgentRuntimeInput):
    """A task named by an action."""

    taskId: str = Field(min_length=1)

    @field_validator("taskId")
    @classmethod
    def validate_task_id(cls, value: str) -> str:
        if not TASK_ID_PATTERN.fullmatch(value):
            raise ValueError("taskId must be a task id, with no path separators")
        return value


class DeleteAgentSessionInputs(AbstractSessionInput):
    sessionId: str = Field(min_length=1)
