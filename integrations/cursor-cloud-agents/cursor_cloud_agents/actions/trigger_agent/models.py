from __future__ import annotations

from typing import Any

from pydantic import Field

from cursor_cloud_agents.actions.abstract_action_input import AbstractCursorActionInput


class TriggerAgentInputs(AbstractCursorActionInput):
    agentId: str = Field(min_length=1)
    reportCompletion: bool = False
    prompt: str | None = None
    config: dict[str, Any] | None = None
