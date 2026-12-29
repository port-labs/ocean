from typing import Any, Self

from pydantic import BaseModel, Field, ValidationError, field_validator


class NotionEntityRef(BaseModel):
    id: str = Field(min_length=1)
    type: str | None = None


class NotionParentRef(BaseModel):
    id: str | None = None
    type: str | None = None


class NotionEventData(BaseModel):
    # Comment events name the page the comment is on.
    page_id: str | None = None
    # Data source lifecycle events name the parent database.
    parent: NotionParentRef | None = None


class NotionWebhookEvent(BaseModel):
    """The keys of a Notion webhook payload the processors read.

    Notion sends ids only, never the changed object, so processors re-fetch it.
    Other keys (``authors``, ``updated_blocks`` and so on) are ignored.
    """

    type: str
    entity: NotionEntityRef
    data: NotionEventData = Field(default_factory=NotionEventData)

    @field_validator("data", mode="before")
    @classmethod
    def _empty_data(cls, value: Any) -> Any:
        return value or {}

    @classmethod
    def safe_parse(cls, payload: Any) -> Self | None:
        try:
            return cls.model_validate(payload)
        except ValidationError:
            return None
