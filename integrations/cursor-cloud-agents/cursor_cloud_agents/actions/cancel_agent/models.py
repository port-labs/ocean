from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cursor_cloud_agents.actions.abstract_action_input import AbstractCursorActionInput


class CancelAgentInputs(AbstractCursorActionInput):
    agentId: str = Field(min_length=1)
    runId: str | None = None
    apiVersion: Literal["v0", "v1"] = "v1"


class CancelRunResponse(BaseModel):
    """Body from ``POST /v1/agents/{id}/runs/{runId}/cancel``."""

    model_config = ConfigDict(extra="allow")

    id: str


class StopAgentResponse(BaseModel):
    """Body from ``POST /v0/agents/{id}/stop``."""

    model_config = ConfigDict(extra="allow")

    id: str
