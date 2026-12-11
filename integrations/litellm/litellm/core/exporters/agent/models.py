from pydantic import BaseModel, ConfigDict, Field


class AgentCardSkill(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str | None = None
    name: str | None = None


class AgentCardParams(BaseModel):
    model_config = ConfigDict(extra="allow")

    description: str | None = None
    url: str | None = None
    skills: list[AgentCardSkill] | None = None


class AgentLiteLLMParams(BaseModel):
    model_config = ConfigDict(extra="allow")

    model: str | None = None
    skill_ids: list[str] | None = None
    owner_team: str | None = None


class AgentObjectPermission(BaseModel):
    model_config = ConfigDict(extra="allow")

    mcp_servers: list[str] | None = None


class LiteLLMAgent(BaseModel):
    """Public agent record. Secret fields are removed before this is validated."""

    model_config = ConfigDict(extra="allow")

    agent_id: str = Field(min_length=1)
    agent_name: str | None = None
    enabled: bool | None = None
    execution_mode: str | None = None
    agent_card_params: AgentCardParams | None = None
    litellm_params: AgentLiteLLMParams | None = None
    object_permission: AgentObjectPermission | None = None
