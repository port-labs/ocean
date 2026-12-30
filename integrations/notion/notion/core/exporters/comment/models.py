"""The parts of Notion comments and blocks the comment kind reads."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class OnPage(BaseModel):
    type: Literal["page_id"]
    page_id: str


class OnBlock(BaseModel):
    type: Literal["block_id"]
    block_id: str


# A comment, and a block, sits either on a page or on another block.
Parent = Annotated[OnPage | OnBlock, Field(discriminator="type")]


class Comment(BaseModel):
    model_config = ConfigDict(extra="ignore")

    parent: Parent


class Block(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    type: str
    has_children: bool
    parent: Parent | None = None
