from typing import Literal, NotRequired, Required, TypedDict


class ListProjectOptions(TypedDict):
    org_uuid: Required[str]


class SingleProjectOptions(TypedDict):
    project_uuid: Required[str]


class ListScaVulnerabilityOptions(TypedDict):
    project_uuid: Required[str]
    project_name: NotRequired[str]
    severity: NotRequired[list[Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]] | None]


class SingleScaVulnerabilityOptions(TypedDict):
    project_uuid: Required[str]
    finding_uuid: Required[str]
