import re
from typing import Any, Self

from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

# The agent's own words reach a Port run message untruncated.
MAX_AGENT_TEXT_CHARS = 2000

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
# What `sessions.create` documents for an id it has not issued, which is narrower than the above.
NEW_SESSION_ID_PATTERN = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")

# A run holds one of the pod's action workers until it ends. Chosen rather than derived.
MAX_TIMEOUT_SECONDS = 3600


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


class EngineSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # Absent on some deployments, which is not the same as publishing nothing.
    classMethods: list[PublishedMethod] | None = None


class AgentRuntimeEngine(BaseModel):
    """What this action reads out of an engine. Parsed rather than indexed, so a payload missing
    what the transport is chosen from fails as a reported reason instead of a key error.
    """

    model_config = ConfigDict(extra="ignore")

    spec: EngineSpec = Field(default_factory=EngineSpec)


class TextPart(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str | None = None


class TaskMessage(BaseModel):
    """`parts` is the published spelling; `content` is what the send takes, so both are read."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    content: list[TextPart] = Field(
        default_factory=list, validation_alias=AliasChoices("parts", "content")
    )

    def said(self) -> str:
        joined = " ".join(part.text for part in self.content if part.text)
        return joined[:MAX_AGENT_TEXT_CHARS] if joined else ""


class TaskStatus(BaseModel):
    model_config = ConfigDict(extra="ignore")

    state: str | None = None
    message: TaskMessage | None = None


FAILED_TASK_STATES = frozenset(
    {
        "TASK_STATE_FAILED",
        "TASK_STATE_REJECTED",
        "TASK_STATE_CANCELED",
        "TASK_STATE_CANCELLED",
    }
)


class AgentTask(BaseModel):
    """A task as the A2A endpoints answer with it, on the send that opens it and on the read that
    checks it later."""

    model_config = ConfigDict(extra="ignore")

    id: str | None = None
    contextId: str | None = None
    status: TaskStatus | None = None

    @property
    def state(self) -> str | None:
        return self.status.state if self.status else None

    def failed(self) -> bool:
        return self.state in FAILED_TASK_STATES

    def said(self) -> str:
        """Whatever the agent said about the task, where a failure explains itself. Optional."""
        message = self.status.message if self.status else None
        return message.said() if message else ""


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
        return " ".join(
            part.text
            for part in (self.content.parts if self.content else [])
            if part.text
        )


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
            text=said[:MAX_AGENT_TEXT_CHARS],
        )


class AbstractAgentRuntimeInput(AbstractActionInput):
    """The agent every session action names, validated once where it is interpolated."""

    model_config = ConfigDict(strict=True)

    agentRuntime: str = Field(min_length=1)

    @field_validator("agentRuntime")
    @classmethod
    def validate_resource_name(cls, value: str) -> str:
        if not RESOURCE_NAME_PATTERN.match(value):
            raise ValueError(
                "agentRuntime must be an Agent Runtime resource name, "
                "projects/{project}/locations/{location}/reasoningEngines/{engine}"
            )
        return value


class AbstractSessionInput(AbstractAgentRuntimeInput):
    """A session named by an action. It addresses a URL segment, so a path separator in it would
    reach a different resource."""

    sessionId: str | None = Field(default=None, min_length=1)

    @field_validator("sessionId")
    @classmethod
    def validate_session_id(cls, value: str | None) -> str | None:
        if value is not None and not SESSION_ID_PATTERN.match(value):
            raise ValueError("sessionId must be a session id, with no path separators")
        return value


class SendAgentMessageInputs(AbstractSessionInput):
    message: str = Field(min_length=1)
    userId: str | None = Field(default=None, min_length=1)
    contextId: str | None = Field(default=None, min_length=1)
    classMethod: str | None = Field(default=None, min_length=1)
    apiMode: str | None = Field(default=None, min_length=1)
    timeoutSeconds: float | None = Field(default=None, ge=1, le=MAX_TIMEOUT_SECONDS)
    includeConversation: bool = False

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

    @model_validator(mode="after")
    def require_user_for_session(self) -> Self:
        # The session carries its owner, and the send proves the pair against it.
        if self.sessionId and not self.userId:
            raise ValueError("userId is required when continuing a session")
        return self


class AgentTaskInputs(AbstractAgentRuntimeInput):
    """A task named by an action, read or cancelled. It addresses a URL segment, so a path
    separator in it would reach a different resource."""

    taskId: str = Field(min_length=1)

    @field_validator("taskId")
    @classmethod
    def validate_task_id(cls, value: str) -> str:
        if not TASK_ID_PATTERN.match(value):
            raise ValueError("taskId must be a task id, with no path separators")
        return value


class CreateAgentSessionInputs(AbstractSessionInput):
    userId: str = Field(min_length=1)

    @field_validator("sessionId")
    @classmethod
    def validate_new_session_id(cls, value: str | None) -> str | None:
        """Only the create names a session the API has not seen; the other actions are given one
        back and are held to the wider pattern the inherited validator applies."""
        if value is not None and not NEW_SESSION_ID_PATTERN.match(value):
            raise ValueError(
                "sessionId must be up to 63 characters of lowercase letters, digits and hyphens, "
                "starting and ending with a letter or digit"
            )
        return value

    state: dict[str, Any] | None = None
    displayName: str | None = Field(default=None, min_length=1)
    labels: dict[str, str] | None = None
    ttl: str | None = Field(default=None, min_length=1)

    def body(self) -> dict[str, Any]:
        """The whole session, in the one call that creates it. A field the API refuses takes the
        create down with it, so nothing is left behind to clean up."""
        return {
            key: value
            for key, value in (
                ("userId", self.userId),
                ("sessionState", self.state),
                ("displayName", self.displayName),
                ("labels", self.labels),
                ("ttl", self.ttl),
            )
            if value is not None
        }


class DeleteAgentSessionInputs(AbstractSessionInput):
    sessionId: str = Field(min_length=1)
