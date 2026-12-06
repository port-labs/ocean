from pydantic import BaseModel, ConfigDict, Field


class V1Agent(BaseModel):
    """Agent object on Cursor v1 create responses."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str = Field(min_length=1)
    url: str | None = None


class V1AgentRun(BaseModel):
    """Run object on Cursor v1 agent create and follow-up responses."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str | None = None
    agentId: str | None = None


class CreateAgentV1Response(BaseModel):
    """Body from ``POST /v1/agents``."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    agent: V1Agent
    run: V1AgentRun | None = None
