from typing import TypedDict, NotRequired


class ListUserOptions(TypedDict):
    """Options for listing users."""

    fields: str
    include_groups: NotRequired[bool | None]
    include_applications: NotRequired[bool | None]


class GetUserOptions(TypedDict):
    """Options for getting a single user."""

    user_id: str
    include_groups: NotRequired[bool | None]
    include_applications: NotRequired[bool | None]
    fields: NotRequired[str | None]


class ListGroupOptions(TypedDict):
    """Options for listing groups."""

    # No options currently
