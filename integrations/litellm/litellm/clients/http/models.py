from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class LiteLLMRequest(BaseModel):
    """One call to the proxy. The JSON body stays free-form because each endpoint owns its schema."""

    model_config = ConfigDict(extra="forbid")

    method: str = "GET"
    params: dict[str, str | int | float | bool] | None = None
    body: dict[str, Any] | None = None


class LiteLLMPage(BaseModel):
    """List envelope returned by routes such as GET /v1/skills.

    Array routes such as GET /v1/agents are represented with ``data`` set to
    that array and ``next_page`` left empty.
    """

    model_config = ConfigDict(extra="ignore")

    data: list[dict[str, Any]] = Field(default_factory=list)
    has_more: bool = False
    next_page: str | None = None
