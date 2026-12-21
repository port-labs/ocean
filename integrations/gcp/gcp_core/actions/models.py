from typing import Any, Self

from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from gcp_core.actions.agent_runtime import (
    STREAMING_API_MODES,
    RESOURCE_NAME_PATTERN,
    SESSION_ID_PATTERN,
    TASK_ID_PATTERN,
)

# A run holds one of the pod's action workers until it ends. Both chosen rather than derived.
MAX_TIMEOUT_SECONDS = 3600
MAX_CONVERSATION_TURNS = 1000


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
        return self.declares("message")

    def declares(self, parameter: str) -> bool:
        """A method that publishes its parameters is taken at its word, since the API answers a
        keyword it does not declare with a 400 naming it. One that publishes none cannot refuse
        anything here, and a source-deployed engine takes `user_id` while publishing no list.
        """
        if self.parameters is None:
            return parameter != "message"
        return parameter in (self.parameters.get("properties") or {})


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
    # Reaches the request body, not a URL, and the API constrains no character set.
    contextId: str | None = Field(default=None, min_length=1)
    classMethod: str | None = Field(default=None, min_length=1)
    apiMode: str | None = Field(default=None, min_length=1)
    timeoutSeconds: float | None = Field(default=None, ge=1, le=MAX_TIMEOUT_SECONDS)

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


class GetAgentTaskInputs(AbstractAgentRuntimeInput):
    taskId: str = Field(min_length=1)

    @field_validator("taskId")
    @classmethod
    def validate_task_id(cls, value: str) -> str:
        if not TASK_ID_PATTERN.match(value):
            raise ValueError("taskId must be a task id, with no path separators")
        return value


class CreateAgentSessionInputs(AbstractSessionInput):
    userId: str = Field(min_length=1)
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
    userId: str = Field(min_length=1)


class ReadAgentConversationInputs(AbstractSessionInput):
    sessionId: str = Field(min_length=1)
    pageSize: int | None = Field(default=None, ge=1, le=MAX_CONVERSATION_TURNS)
    orderBy: str | None = Field(default=None, min_length=1)
    filter: str | None = Field(default=None, min_length=1)

    @field_validator("pageSize", mode="before")
    @classmethod
    def whole_numbers_are_counts(cls, value: Any) -> Any:
        return _whole_number(value)
