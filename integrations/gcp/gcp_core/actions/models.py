from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class PublishedMethod(BaseModel):
    """One method an engine publishes, which is what decides how a message reaches it."""

    model_config = ConfigDict(extra="ignore")

    name: str
    # Absent reads as the unary mode, which carries no message: an engine publishing a method this
    # cannot place is refused by name rather than by a missing key.
    api_mode: str = ""
    parameters: dict[str, Any] | None = None

    def accepts_a_message(self) -> bool:
        """A streaming method is not obliged to take a `message`: `streaming_agent_run_with_events`
        takes a single `request_json` instead."""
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
