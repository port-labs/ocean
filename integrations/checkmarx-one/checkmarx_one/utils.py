from enum import StrEnum
from typing import NamedTuple


class ObjectKind(StrEnum):
    """Enum for Checkmarx One resource kinds."""

    PROJECT = "project"
    SCAN = "scan"
    API_SEC = "api-security"
    SAST = "sast"
    KICS = "kics"
    DAST_SCAN_ENVIRONMENT = "dast-scan-environment"
    DAST_SCAN = "dast-scan"
    DAST_SCAN_RESULT = "dast-scan-result"
    APPLICATION = "application"


class ScanResultObjectKind(StrEnum):
    """Enum for Checkmarx One scan result resource kinds."""

    SCA = "sca"
    CONTAINERS = "containers"


class IgnoredError(NamedTuple):
    status: int | str
    message: str | None = None
    type: str | None = None


def sast_visible_columns() -> list[str]:
    """Columns to request for SAST results (API hyphenated keys) including scan-id."""
    return [
        "scan-id",
        "result-hash",
        "result-id",
        "path-system-id",
        "query-ids",
        "query-name",
        "language",
        "group",
        "cwe-id",
        "severity",
        "similarity-id",
        "confidence-level",
        "compliance",
        "first-time-scan-id",
        "first-found-at",
        "status",
        "state",
        "nodes",
    ]
