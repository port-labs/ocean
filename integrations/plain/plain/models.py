from pydantic import BaseModel, ConfigDict, Field


class ThreadFieldSchema(BaseModel):
    """A workspace thread field definition, as returned by Plain."""

    model_config = ConfigDict(extra="ignore")

    key: str
    type: str
    enumValues: list[str] = Field(default_factory=list)
