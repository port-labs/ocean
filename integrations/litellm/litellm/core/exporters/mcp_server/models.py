from pydantic import BaseModel, ConfigDict, Field


class LiteLLMMcpServer(BaseModel):
    """Public MCP server record. Credential objects are removed before validation."""

    model_config = ConfigDict(extra="allow")

    server_id: str = Field(min_length=1)
    server_name: str | None = None
    alias: str | None = None
    description: str | None = None
    url: str | None = None
    transport: str | None = None
    auth_type: str | None = None
    approval_status: str | None = None
