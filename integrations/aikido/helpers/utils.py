from typing import NamedTuple


class IgnoredError(NamedTuple):
    status: int | str
    message: str | None = None
    type: str | None = None
