from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from cursor_cloud_agents.actions.abstract_action_input import AbstractCursorActionInput


class TriggerAgentInputs(AbstractCursorActionInput):
    agentId: str = Field(min_length=1)
    reportCompletion: bool = False
    prompt: str | None = None
    config: dict[str, Any] | None = None


class TriggerAgentRun(BaseModel):
    """One Cursor agent run in a follow-up API response."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str | None = None
    agentId: str | None = None


class TriggerAgentResponse(BaseModel):
    """Body from ``POST /v1/agents/{agentId}/runs``."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    run: TriggerAgentRun | None = None
