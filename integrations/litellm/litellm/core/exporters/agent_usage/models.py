from datetime import date
from typing import NamedTuple

from pydantic import BaseModel, ConfigDict, Field

from litellm.core.exporters.model_cost.models import DailySpendMetadata, SpendMetrics


class AgentLink(NamedTuple):
    """What a usage record says about the agent it names."""

    name: str | None
    in_catalog: bool


class AgentMetadata(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # Filled from the proxy's agents table, so it is empty for agents defined
    # in the proxy config and for ids that name no agent.
    agent_name: str | None = None


class AgentEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    metrics: SpendMetrics
    metadata: AgentMetadata = Field(default_factory=AgentMetadata)


class AgentBreakdown(BaseModel):
    model_config = ConfigDict(extra="ignore")

    entities: dict[str, AgentEntry] = Field(default_factory=dict)
    models: dict[str, object] = Field(default_factory=dict)


class AgentDay(BaseModel):
    model_config = ConfigDict(extra="ignore")

    date: date
    # The day's A2A totals, across agents.
    metrics: SpendMetrics = Field(default_factory=SpendMetrics)
    breakdown: AgentBreakdown = Field(default_factory=AgentBreakdown)

    @property
    def entries(self) -> dict[str, AgentEntry]:
        return self.breakdown.entities


class AgentActivityResponse(BaseModel):
    """GET /agent/daily/activity/aggregated: one result per day with A2A calls."""

    model_config = ConfigDict(extra="ignore")

    results: list[AgentDay]
    metadata: DailySpendMetadata = Field(default_factory=DailySpendMetadata)
