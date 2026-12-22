from pydantic import BaseModel, ConfigDict, Field


class LiteLLMAgent(BaseModel):
    """An agent from GET /v1/agents. Only the identifier is required."""

    model_config = ConfigDict(extra="allow")

    agent_id: str = Field(min_length=1)
