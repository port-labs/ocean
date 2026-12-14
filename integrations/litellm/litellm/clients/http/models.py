from typing import Any

from pydantic import BaseModel, ConfigDict


class LiteLLMRequest(BaseModel):
    """One call to the proxy. The JSON body stays free-form because each endpoint owns its schema."""

    model_config = ConfigDict(extra="forbid")

    method: str = "GET"
    params: dict[str, str | int | float | bool] | None = None
    body: dict[str, Any] | None = None


class LiteLLMPage(BaseModel):
    """List page. ``has_more`` says whether to continue; ``next_page`` says where.

    Envelope routes such as GET /v1/skills send all three fields. Array routes
    such as GET /v1/agents are read as ``data`` with ``has_more`` false.
    """

    model_config = ConfigDict(extra="ignore")

    data: list[dict[str, Any]]
    has_more: bool = False
    next_page: str | None = None
