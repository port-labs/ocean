from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

# Cursor v1 run lifecycle (see Cloud Agents API + catalog blueprint).
_V1_ACTIVE_RUN_STATUSES = frozenset(
    {"CREATING", "RUNNING", "WAITING_FOR_BACKGROUND_WORK"}
)
_V1_TERMINAL_RUN_STATUSES = frozenset({"FINISHED", "ERROR", "CANCELLED", "EXPIRED"})

_PORT_RUN_OUTPUT_KEYS = frozenset(
    {"summary", "result", "git", "durationMs", "prUrls", "branches"}
)


class V1Agent(BaseModel):
    """Agent object on Cursor v1 create responses."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str = Field(min_length=1)
    url: str | None = None


class V1AgentRun(BaseModel):
    """Run resource on v1 create, follow-up, and ``GET …/runs/{runId}`` (poll) responses."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str | None = None
    agentId: str | None = None
    status: str | None = None
    summary: str | None = None
    result: str | None = None
    git: Any | None = None
    durationMs: int | None = None
    prUrls: list[str] | None = None
    branches: list[str] | None = None

    def status_is_terminal(self) -> bool:
        status = self.status
        if not isinstance(status, str):
            return False
        if status in _V1_TERMINAL_RUN_STATUSES:
            return True
        return status not in _V1_ACTIVE_RUN_STATUSES and status != ""

    def reported_status(self) -> str:
        if isinstance(self.status, str) and self.status:
            return self.status
        return "UNKNOWN"

    def completion_message(self, agent_id: str, run_id: str) -> str:
        if isinstance(self.summary, str) and self.summary.strip():
            return self.summary
        if isinstance(self.result, str) and self.result.strip():
            return self.result
        status = self.reported_status()
        return f"Cursor agent {agent_id} run {run_id} finished with status {status}"

    def port_output_extras(self) -> dict[str, object]:
        return {
            key: value
            for key in _PORT_RUN_OUTPUT_KEYS
            if (value := getattr(self, key)) is not None
        }


class CreateAgentV1Response(BaseModel):
    """Body from ``POST /v1/agents``."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    agent: V1Agent
    run: V1AgentRun | None = None
