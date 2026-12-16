from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from port_ocean.core.handlers.actions import AbstractActionInput


class CancelAgentInputs(AbstractActionInput):
    agentId: str = Field(min_length=1)
    runId: str | None = None
    apiVersion: Literal["v0", "v1"] = "v1"


class GetAgentResponse(BaseModel):
    """Body from ``GET /v1/agents/{id}``."""

    model_config = ConfigDict(extra="allow")

    id: str | None = None
    latestRunId: str | None = None


class CancelRunResponse(BaseModel):
    """Body from ``POST /v1/agents/{id}/runs/{runId}/cancel``."""

    model_config = ConfigDict(extra="allow")

    id: str


class StopAgentResponse(BaseModel):
    """Body from ``POST /v0/agents/{id}/stop``."""

    model_config = ConfigDict(extra="allow")

    id: str
