from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from litellm.core.exporters.model_cost.models import DailySpendMetadata, SpendMetrics


class ListedAgent(BaseModel):
    """The fields of a GET /v1/agents item that agent usage reads."""

    model_config = ConfigDict(extra="ignore")

    agent_id: str = Field(min_length=1)
    agent_name: str | None = None
    enabled: bool | None = None


class AgentLink(BaseModel):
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


class AgentDay(BaseModel):
    model_config = ConfigDict(extra="ignore")

    date: date
    # The day's A2A totals, across agents.
    metrics: SpendMetrics = Field(default_factory=SpendMetrics)
    breakdown: AgentBreakdown = Field(default_factory=AgentBreakdown)


class AgentActivityResponse(BaseModel):
    """GET /agent/daily/activity/aggregated: one result per day with A2A calls."""

    model_config = ConfigDict(extra="ignore")

    results: list[AgentDay]
    metadata: DailySpendMetadata = Field(default_factory=DailySpendMetadata)
