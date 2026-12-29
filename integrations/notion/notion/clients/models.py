from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class NotionRequestStatus(BaseModel):
    """Set by Search, Query a data source and List comments when a result was cut
    short, for example at Query's 10,000-row cap, even though ``has_more`` is false."""

    type: Literal["complete", "incomplete"] = "complete"
    incomplete_reason: str | None = None


class NotionListResponse(BaseModel):
    """The envelope of every paginated Notion endpoint."""

    model_config = ConfigDict(extra="ignore")

    results: list[dict[str, Any]] = []
    next_cursor: str | None = None
    has_more: bool = False
    request_status: NotionRequestStatus | None = None

    @property
    def is_incomplete(self) -> bool:
        return (
            self.request_status is not None and self.request_status.type == "incomplete"
        )


class SearchFilter(BaseModel):
    property: Literal["object"] = "object"
    value: Literal["page", "data_source"]


class LastEditedSort(BaseModel):
    """Search can sort by ``last_edited_time`` only."""

    timestamp: Literal["last_edited_time"] = "last_edited_time"
    direction: Literal["ascending", "descending"] = "descending"


class SearchRequest(BaseModel):
    """The body of POST /search, without paging."""

    filter: SearchFilter
    sort: LastEditedSort | None = None


class OnOrAfter(BaseModel):
    on_or_after: str


class LastEditedFilter(BaseModel):
    timestamp: Literal["last_edited_time"] = "last_edited_time"
    last_edited_time: OnOrAfter


class DataSourceQuery(BaseModel):
    """The body of POST /data_sources/{id}/query, without paging."""

    filter: LastEditedFilter | None = None


class NotionParent(BaseModel):
    """Where a Notion object lives. Only the key matching ``type`` is set."""

    model_config = ConfigDict(extra="ignore")

    type: str | None = None
    page_id: str | None = None
    block_id: str | None = None
    database_id: str | None = None
    data_source_id: str | None = None
    workspace: bool | None = None


class NotionObject(BaseModel):
    """The keys the integration reads from any page, data source, database or
    comment. The raw object itself is what's yielded to the mapping."""

    model_config = ConfigDict(extra="ignore")

    object: str | None = None
    id: str | None = None
    in_trash: bool = False
    parent: NotionParent = NotionParent()
    last_edited_time: str | None = None

    @classmethod
    def of(cls, item: dict[str, Any]) -> "NotionObject":
        return cls.model_validate(item or {})

    def is_live(self, object_type: str) -> bool:
        return self.object == object_type and not self.in_trash


class DataSourceRef(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str


class NotionDatabase(BaseModel):
    """The part of a database object the live events read: its data sources."""

    model_config = ConfigDict(extra="ignore")

    data_sources: list[DataSourceRef] = []
