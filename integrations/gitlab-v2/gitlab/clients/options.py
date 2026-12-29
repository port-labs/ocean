from typing import Literal, NotRequired, TypedDict


class IssueOptions(TypedDict):
    """Options for fetching issues."""

    issue_type: NotRequired[Literal["issue", "incident", "test_case", "task"] | None]
    labels: NotRequired[str | None]
    non_archived: NotRequired[bool]
    state: NotRequired[Literal["opened", "closed"] | None]
    updated_after: NotRequired[str | None]
