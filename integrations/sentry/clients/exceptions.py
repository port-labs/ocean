from typing import NamedTuple

from loguru import logger


class IgnoredError(NamedTuple):
    status: int | str
    message: str | None = None


class ResourceNotFoundError(Exception):

    def __init__(self, message: str) -> None:
        logger.warning(message)
        super().__init__(message)
