from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from cursor_cloud_agents.actions.abstract_action_input import AbstractCursorActionInput
from cursor_cloud_agents.actions.cursor_models import V1AgentRun


class TriggerAgentInputs(AbstractCursorActionInput):
    agentId: str = Field(min_length=1)
    reportCompletion: bool = False
    prompt: str | None = None
    config: dict[str, Any] | None = None


class TriggerAgentResponse(BaseModel):
    """Body from ``POST /v1/agents/{agentId}/runs``."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    run: V1AgentRun | None = None
