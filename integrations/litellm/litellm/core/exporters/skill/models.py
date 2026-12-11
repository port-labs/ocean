from pydantic import BaseModel, ConfigDict, Field


class LiteLLMSkill(BaseModel):
    """One skill from GET /v1/skills?custom_llm_provider=litellm_proxy."""

    model_config = ConfigDict(extra="allow")

    id: str = Field(min_length=1)
    display_title: str | None = None
    description: str | None = None
    source: str | None = None
    type: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
