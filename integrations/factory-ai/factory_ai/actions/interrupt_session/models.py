from __future__ import annotations

from typing import Literal

from pydantic import ConfigDict, Field

from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from factory_ai.core.models import FactoryModel

SessionExecutionStatus = Literal["idle", "pending", "running"]


class InterruptSessionInputs(AbstractActionInput):
    model_config = ConfigDict(strict=True)
    sessionId: str = Field(min_length=1)


class InterruptSessionResponse(FactoryModel):
    """``POST /api/v0/sessions/{sessionId}/interrupt`` response body."""

    status: SessionExecutionStatus
