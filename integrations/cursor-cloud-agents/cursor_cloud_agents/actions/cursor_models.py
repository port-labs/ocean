from pydantic import BaseModel, ConfigDict


class V1AgentRun(BaseModel):
    """Run object on Cursor v1 agent create and follow-up responses."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str | None = None
    agentId: str | None = None
