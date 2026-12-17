from pydantic import BaseModel, ConfigDict, Field


class LiteLLMMcpServer(BaseModel):
    """An MCP server from GET /v1/mcp/server. Only the identifier is required."""

    model_config = ConfigDict(extra="allow")

    server_id: str = Field(min_length=1)
