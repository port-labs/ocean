from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class LiteLLMMemory(BaseModel):
    """A memory entry from GET /v1/memory. Only the identifier is required."""

    model_config = ConfigDict(extra="allow")

    memory_id: str = Field(min_length=1)


class MemoryPage(BaseModel):
    """One page of GET /v1/memory. ``total`` counts every visible entry."""

    model_config = ConfigDict(extra="ignore")

    memories: list[dict[str, Any]]
    total: int = Field(ge=0)
