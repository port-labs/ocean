import re
from typing import Any, Self

from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from gcp_core.actions.agent_runtime import (
    RESOURCE_NAME_PATTERN,
    SESSION_ID_PATTERN,
    TASK_ID_PATTERN,
)

# A run holds one of the pod's action workers until it ends. Both chosen rather than derived.
MAX_TIMEOUT_SECONDS = 3600
MAX_CONVERSATION_TURNS = 1000

# A google-duration, held to the API's own minimum and to the format's own bounds. Checked here
# because the refusal arrives after the session exists. ASCII digits only: a Unicode digit parses
# as a number and would otherwise pass both checks.
SESSION_TTL_PATTERN = re.compile(r"^[0-9]+(\.[0-9]{1,9})?s\Z")
MIN_SESSION_TTL_SECONDS = 86_400
MAX_SESSION_TTL_SECONDS = 315_576_000_000


def _whole_number(value: Any) -> Any:
    """Port types a numeric input as `number`; these reach the API as counts."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


class PublishedMethod(BaseModel):
    """One method an engine publishes, which is what decides how a message reaches it."""

    model_config = ConfigDict(extra="ignore")

    name: str
    # Absent reads as the unary mode.
    api_mode: str = ""
    parameters: dict[str, Any] | None = None

    def accepts_a_message(self) -> bool:
        """A method is not obliged to take a `message`: `streaming_agent_run_with_events` takes a
        single `request_json` instead."""
        properties = (self.parameters or {}).get("properties") or {}
        return "message" in properties


class EngineSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    classMethods: list[PublishedMethod] = Field(default_factory=list)


class AgentRuntimeEngine(BaseModel):
    """What this action reads out of an engine. Parsed rather than indexed, so a payload missing
    what the transport is chosen from fails as a reported reason instead of a key error.
    """

    model_config = ConfigDict(extra="ignore")

    spec: EngineSpec = Field(default_factory=EngineSpec)

    def publishes(self, class_method: str) -> bool:
        return any(method.name == class_method for method in self.spec.classMethods)


class SendAgentMessageInputs(AbstractActionInput):
    model_config = ConfigDict(strict=True)

    agentRuntime: str = Field(min_length=1)
    message: str = Field(min_length=1)
    sessionId: str | None = None
    userId: str | None = None
    classMethod: str | None = None
    timeoutSeconds: float | None = Field(default=None, ge=1, le=MAX_TIMEOUT_SECONDS)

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
        # A read under the wrong user answers an empty success rather than an error.
        if self.sessionId and not self.userId:
            raise ValueError("userId is required when continuing a session")
        return self


class GetAgentTaskInputs(AbstractActionInput):
    model_config = ConfigDict(strict=True)

    agentRuntime: str = Field(min_length=1)
    taskId: str = Field(min_length=1)
    historyLength: int | None = Field(default=None, ge=0)

    @field_validator("historyLength", mode="before")
    @classmethod
    def whole_numbers_are_counts(cls, value: Any) -> Any:
        return _whole_number(value)

    @field_validator("agentRuntime")
    @classmethod
    def validate_resource_name(cls, value: str) -> str:
        if not RESOURCE_NAME_PATTERN.match(value):
            raise ValueError(
                "agentRuntime must be an Agent Runtime resource name, "
                "projects/{project}/locations/{location}/reasoningEngines/{engine}"
            )
        return value

    @field_validator("taskId")
    @classmethod
    def validate_task_id(cls, value: str) -> str:
        if not TASK_ID_PATTERN.match(value):
            raise ValueError("taskId must be a task id, with no path separators")
        return value


class _AgentRuntimeInput(AbstractActionInput):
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


class CreateAgentSessionInputs(_AgentRuntimeInput):
    userId: str = Field(min_length=1)
    sessionId: str | None = None
    # The session's own memory, which takes values of any shape.
    state: dict[str, Any] | None = None
    displayName: str | None = None
    # The API takes text only, and refuses the rest after the session exists.
    labels: dict[str, str] | None = None
    ttl: str | None = None

    @field_validator("sessionId")
    @classmethod
    def validate_session_id(cls, value: str | None) -> str | None:
        if value is not None and not SESSION_ID_PATTERN.match(value):
            raise ValueError("sessionId must be a session id, with no path separators")
        return value

    @field_validator("ttl")
    @classmethod
    def validate_ttl(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if not SESSION_TTL_PATTERN.match(value):
            raise ValueError(
                "ttl must be a number of seconds with a trailing s, for example 86400s"
            )
        seconds = float(value[:-1])
        if seconds < MIN_SESSION_TTL_SECONDS:
            raise ValueError(
                f"ttl must be at least {MIN_SESSION_TTL_SECONDS}s, which is the minimum the "
                "API accepts"
            )
        if seconds > MAX_SESSION_TTL_SECONDS:
            raise ValueError(
                f"ttl must be at most {MAX_SESSION_TTL_SECONDS}s, which is the longest duration "
                "the API's own format carries"
            )
        return value

    def metadata(self) -> dict[str, Any]:
        """What the session carries beyond the conversation itself, in one patch or none."""
        return {
            key: value
            for key, value in (
                ("displayName", self.displayName),
                ("labels", self.labels),
                ("ttl", self.ttl),
            )
            if value is not None
        }


class DeleteAgentSessionInputs(_AgentRuntimeInput):
    sessionId: str = Field(min_length=1)
    userId: str = Field(min_length=1)

    @field_validator("sessionId")
    @classmethod
    def validate_session_id(cls, value: str) -> str:
        if not SESSION_ID_PATTERN.match(value):
            raise ValueError("sessionId must be a session id, with no path separators")
        return value


class ReadAgentConversationInputs(_AgentRuntimeInput):
    sessionId: str = Field(min_length=1)
    pageSize: int | None = Field(default=None, ge=1, le=MAX_CONVERSATION_TURNS)
    orderBy: str | None = None
    filter: str | None = None

    @field_validator("pageSize", mode="before")
    @classmethod
    def whole_numbers_are_counts(cls, value: Any) -> Any:
        return _whole_number(value)

    @field_validator("sessionId")
    @classmethod
    def validate_session_id(cls, value: str) -> str:
        if not SESSION_ID_PATTERN.match(value):
            raise ValueError("sessionId must be a session id, with no path separators")
        return value
