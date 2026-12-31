from enum import StrEnum


class ObjectKind(StrEnum):
    """Every kind the integration syncs. The only place kinds are defined."""

    USER = "user"
    DATABASE = "database"
    DATA_SOURCE = "data-source"
    PAGE = "page"
    COMMENT = "comment"
