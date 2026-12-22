from typing import Literal, TypedDict

from pydantic import BaseModel

from clients.literals import IssueStatusLiteral, IssueTypeLiteral


class ListRepositoriesOptions(TypedDict):
    include_inactive: bool


class ListContainersOptions(TypedDict):
    filter_status: Literal["all", "active", "inactive"]


class IssuesOptions(BaseModel):
    filter_status: IssueStatusLiteral | None = None
    filter_severities: str | None = None  # comma-joined list e.g. "critical,high"
    filter_issue_type: IssueTypeLiteral | None = None
