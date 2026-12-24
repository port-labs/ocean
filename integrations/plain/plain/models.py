from pydantic import BaseModel, ConfigDict, Field


class ThreadFieldSchema(BaseModel):
    """A workspace thread field definition, as returned by Plain."""

    model_config = ConfigDict(extra="ignore")

    key: str
    type: str
    enumValues: list[str] = Field(default_factory=list)


class ThreadLink(BaseModel):
    """An issue or thread linked to a thread (Jira, Linear, another Plain thread...)."""

    model_config = ConfigDict(extra="ignore")

    id: str
    sourceType: str
    sourceId: str
    title: str | None = None
    url: str | None = None
    status: str | None = None
    linkType: str | None = None


class ThreadLinkEdge(BaseModel):
    model_config = ConfigDict(extra="ignore")

    node: ThreadLink


class ThreadLinksPageInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    hasNextPage: bool = False


class ThreadLinksConnection(BaseModel):
    """The first page of a thread's ``links`` connection."""

    model_config = ConfigDict(extra="ignore")

    pageInfo: ThreadLinksPageInfo = Field(default_factory=ThreadLinksPageInfo)
    edges: list[ThreadLinkEdge] = Field(default_factory=list)
