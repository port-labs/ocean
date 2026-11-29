from pydantic import BaseModel, ConfigDict

from cursor_cloud_agents.actions.cursor_models import V1AgentRun


class CreateAgentV1Agent(BaseModel):
    """Agent object on ``POST /v1/agents`` responses."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str | None = None
    url: str | None = None


class CreateAgentV1Response(BaseModel):
    """Body from ``POST /v1/agents``."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    agent: CreateAgentV1Agent | None = None
    run: V1AgentRun | None = None
