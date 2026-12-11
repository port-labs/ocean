from typing import NamedTuple


class IgnoredError(NamedTuple):
    status: int
    message: str
