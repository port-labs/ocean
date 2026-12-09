from typing import NotRequired, TypedDict


class ProjectOptions(TypedDict):
    include_members: bool


class BuildOptions(TypedDict):
    lookback_days: int
    include_vcs: NotRequired[bool]


class DockerTagOptions(TypedDict):
    include_remote_cache: bool
    repositories: NotRequired[list[str] | None]


class ArtifactOptions(TypedDict):
    modified_since_days: int
    repositories: NotRequired[list[str] | None]


class VulnerabilityOptions(TypedDict):
    severities: list[str]
    repositories: NotRequired[list[str] | None]
