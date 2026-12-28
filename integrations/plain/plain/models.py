from pydantic import BaseModel, ConfigDict, Field

from plain.constants import OPEN_DISCUSSION_STATUS, SLACK_DISCUSSION_CHANNEL_TYPE


class ThreadFieldSchema(BaseModel):
    """A workspace thread field definition, as returned by Plain."""

    model_config = ConfigDict(extra="ignore")

    key: str
    type: str
    enumValues: list[str] = Field(default_factory=list)


class Workspace(BaseModel):
    """The Plain workspace the API key belongs to."""

    model_config = ConfigDict(extra="ignore")

    id: str
    name: str | None = None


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


class DiscussionChannelDetails(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    typename: str | None = Field(default=None, alias="__typename")


class ThreadDiscussion(BaseModel):
    """The few fields of a thread discussion needed to pick where to send a message."""

    model_config = ConfigDict(extra="ignore")

    id: str
    threadId: str | None = None
    status: str | None = None
    channelDetails: DiscussionChannelDetails | None = None

    @property
    def is_open_slack(self) -> bool:
        return (
            self.status == OPEN_DISCUSSION_STATUS
            and self.channelDetails is not None
            and self.channelDetails.typename == SLACK_DISCUSSION_CHANNEL_TYPE
        )
