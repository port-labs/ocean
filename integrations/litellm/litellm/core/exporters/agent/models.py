from pydantic import BaseModel, ConfigDict, Field


class LiteLLMAgent(BaseModel):
    """An agent from GET /v1/agents. Only the identifier is required."""

    model_config = ConfigDict(extra="allow")

    agent_id: str = Field(min_length=1)


class McpServerRef(BaseModel):
    """The fields an agent can name an MCP server by."""

    server_id: str = Field(min_length=1)
    alias: str | None = None
    server_name: str | None = None
