from typing import Literal, NotRequired, Required, TypedDict


class ListProjectOptions(TypedDict):
    """Options for listing projects."""

    pass


class SingleProjectOptions(TypedDict):
    """Options for fetching a single project."""

    project_id: Required[str]


class ListScanOptions(TypedDict):
    """Options for listing scans."""

    project_names: NotRequired[list[str] | None]
    branches: NotRequired[list[str] | None]
    statuses: NotRequired[
        list[Literal["Queued", "Running", "Completed", "Failed", "Partial", "Canceled"]]
        | None
    ]
    from_date: NotRequired[str | None]


class SingleScanOptions(TypedDict):
    """Options for fetching a single scan."""

    scan_id: Required[str]


class ListApiSecOptions(TypedDict):
    """Options for listing API sec scan results."""

    scan_id: Required[str]


class ListScanResultOptions(TypedDict):
    """Options for listing scan results."""

    type: str
    scan_id: Required[str]
    project_id: Required[str]
    severity: NotRequired[
        list[Literal["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]] | None
    ]
    state: NotRequired[
        list[
            Literal[
                "TO_VERIFY",
                "CONFIRMED",
                "URGENT",
                "NOT_EXPLOITABLE",
                "PROPOSED_NOT_EXPLOITABLE",
                "FALSE_POSITIVE",
            ]
        ]
        | None
    ]
    status: NotRequired[list[Literal["NEW", "RECURRENT", "FIXED"]] | None]
    exclude_result_types: NotRequired[Literal["DEV_AND_TEST", "NONE"] | None]


class ListKicsOptions(TypedDict):
    """Options for listing KICS scan results (IaC Security)."""

    scan_id: Required[str]
    project_id: Required[str]
    severity: NotRequired[
        list[Literal["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]] | None
    ]
    status: NotRequired[list[Literal["NEW", "RECURRENT", "FIXED"]] | None]


class ListSastOptions(TypedDict, total=False):
    """Options for listing SAST scan results."""

    scan_id: Required[str]
    project_id: Required[str]
    compliance: NotRequired[str | None]
    group: NotRequired[str | None]
    include_nodes: NotRequired[bool]
    language: NotRequired[list[str] | None]
    result_id: NotRequired[str | None]
    severity: NotRequired[
        list[Literal["critical", "high", "medium", "low", "info"]] | None
    ]
    status: NotRequired[list[Literal["new", "recurrent", "fixed"]] | None]
    category: NotRequired[str | None]
    state: NotRequired[
        list[
            Literal[
                "to_verify",
                "not_exploitable",
                "proposed_not_exploitable",
                "confirmed",
                "urgent",
            ]
        ]
        | None
    ]
    visible_columns: NotRequired[list[str] | None]


class ListDastScanEnvironmentOptions(TypedDict):
    """Options for listing DAST scan environments."""

    search: NotRequired[str | None]


class ListDastScanOptions(TypedDict):
    """Options for listing DAST scans."""

    environment_id: Required[str]
    scan_type: NotRequired[Literal["DAST", "DASTAPI"] | None]
    updated_from_date: Required[str]
    max_results: Required[int]


class ListDastScanResultOptions(TypedDict):
    """Options for listing DAST results for a scan."""

    dast_scan_id: Required[str]
    dast_project_id: Required[str]
    severity: NotRequired[
        list[Literal["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]] | None
    ]
    status: NotRequired[list[Literal["NEW", "RECURRENT"]] | None]
    state: NotRequired[
        list[
            Literal[
                "TO_VERIFY",
                "NOT_EXPLOITABLE",
                "PROPOSED_NOT_EXPLOITABLE",
                "CONFIRMED",
                "URGENT",
            ]
        ]
        | None
    ]


class ListApplicationOptions(TypedDict):
    """Options for listing applications."""

    tag_keys: NotRequired[list[str] | None]
    tag_values: NotRequired[list[str] | None]


class SingleApplicationOptions(TypedDict):
    """Options for fetching a single application."""

    application_id: Required[str]
