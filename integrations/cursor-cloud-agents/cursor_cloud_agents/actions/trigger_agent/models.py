from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from cursor_cloud_agents.actions.cursor_models import V1AgentRun


class TriggerAgentInputs(AbstractActionInput):
    """Port inputs for ``trigger_agent`` (launch when ``agentId`` is blank, else follow-up)."""

    model_config = ConfigDict(strict=True)

    agentId: str = ""
    apiVersion: str = "v1"
    prompt: str | None = None
    repository: str | None = None
    ref: str | None = None
    prUrl: str | None = None
    model: object | None = None
    autoCreatePr: bool | None = None
    reportCompletion: bool = False
    enablePortMcp: bool = False
    config: dict[str, Any] | None = None

    @field_validator("agentId", mode="before")
    @classmethod
    def stringify_id(cls, value: str | None) -> str:
        return value or ""


class TriggerAgentResponse(BaseModel):
    """Body from ``POST /v1/agents/{agentId}/runs``."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    run: V1AgentRun | None = None
