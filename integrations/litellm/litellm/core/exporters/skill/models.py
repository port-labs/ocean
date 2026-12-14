from pydantic import BaseModel, ConfigDict, Field


class LiteLLMSkill(BaseModel):
    """A skill from GET /v1/skills?custom_llm_provider=litellm_proxy. Only the identifier is required."""

    model_config = ConfigDict(extra="allow")

    id: str = Field(min_length=1)
