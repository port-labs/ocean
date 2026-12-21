from pydantic import BaseModel, ConfigDict, Field

from litellm.core.exporters.model_cost.models import DailySpendMetadata, SpendMetrics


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


class AgentDay(BaseModel):
    model_config = ConfigDict(extra="ignore")

    date: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    breakdown: AgentBreakdown = Field(default_factory=AgentBreakdown)


class AgentActivityResponse(BaseModel):
    """GET /agent/daily/activity/aggregated: one result per day with A2A calls."""

    model_config = ConfigDict(extra="ignore")

    results: list[AgentDay]
    metadata: DailySpendMetadata = Field(default_factory=DailySpendMetadata)
