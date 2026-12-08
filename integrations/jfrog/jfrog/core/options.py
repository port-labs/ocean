from typing import NotRequired, Optional, TypedDict


class ProjectOptions(TypedDict):
    include_members: bool


class BuildOptions(TypedDict):
    lookback_days: int
    include_vcs: NotRequired[bool]


class DockerTagOptions(TypedDict):
    include_remote_cache: bool
    repositories: NotRequired[Optional[list[str]]]


class ArtifactOptions(TypedDict):
    modified_since_days: int
    repositories: NotRequired[Optional[list[str]]]


class VulnerabilityOptions(TypedDict):
    severities: list[str]
    repositories: NotRequired[Optional[list[str]]]
