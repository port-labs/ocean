from typing import TypedDict, NotRequired, Literal, Required


class PullRequestSelectorOptions(TypedDict):
    """Options for filtering pull requests."""

    user_role: NotRequired[Literal["member", "contributor", "admin", "owner"] | None]
    repo_query: NotRequired[str | None]
    pull_request_query: Required[str]
