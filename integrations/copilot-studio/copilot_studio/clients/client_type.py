from enum import StrEnum


class ClientType(StrEnum):
    """One value per client transport in clients/."""

    HTTP = "http"
