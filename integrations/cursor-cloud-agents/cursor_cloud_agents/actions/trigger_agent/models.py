from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict

from cursor_cloud_agents.actions.abstract_action_input import AbstractCursorActionInput
from cursor_cloud_agents.actions.cursor_models import V1AgentRun


class TriggerAgentInputs(AbstractCursorActionInput):
    """Port inputs for ``trigger_agent`` (launch when ``agentId`` is absent, else follow-up)."""

    agentId: str | None = None
    apiVersion: str = "v1"
    prompt: str | None = None
    repository: str | None = None
    ref: str | None = None
    prUrl: str | None = None
    model: object | None = None
    autoCreatePr: bool | None = None
    reportCompletion: bool = False
    config: dict[str, Any] | None = None


class TriggerAgentResponse(BaseModel):
    """Body from ``POST /v1/agents/{agentId}/runs``."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    run: V1AgentRun | None = None
