from typing import Literal

from port_ocean.core.handlers.port_app_config.api import APIPortAppConfig
from port_ocean.core.handlers.port_app_config.models import (
    PortAppConfig,
    ResourceConfig,
    Selector,
)
from port_ocean.core.integrations.base import BaseIntegration
from pydantic.v1 import Field

from jfrog.helpers.utils import ObjectKind

Severity = Literal["Critical", "High", "Medium", "Low", "Unknown"]


class ProjectSelector(Selector):
    include_members: bool = Field(
        default=False,
        alias="includeMembers",
        title="Include members",
        description=(
            "Also sync each project's users and groups with their roles. "
            "Costs two extra API calls per project."
        ),
    )


class ProjectResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.PROJECT] = Field(
        title="JFrog Project",
        description="JFrog projects.",
    )
    selector: ProjectSelector = Field(
        title="Project Selector",
        description="Whether to include project members.",
    )


class RepositoryResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.REPOSITORY] = Field(
        title="JFrog Repository",
        description="Local, remote, virtual and federated repositories.",
    )


class BuildSelector(Selector):
    lookback_days: int = Field(
        default=90,
        alias="lookbackDays",
        ge=1,
        le=3650,
        title="Lookback days",
        description="Sync builds with a run started in the last N days. Default is 90.",
    )
    include_vcs: bool = Field(
        default=False,
        alias="includeVcs",
        title="Include VCS",
        description=(
            "Read the build-info of each build's latest run for its VCS revision, "
            "branch and message. Costs one extra API call per build."
        ),
    )


class BuildResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.BUILD] = Field(
        title="JFrog Build",
        description="Builds, one per build name, with their latest run and promotion.",
    )
    selector: BuildSelector = Field(
        title="Build Selector",
        description="Time window and whether to read VCS details.",
    )


class DockerTagSelector(Selector):
    include_remote_cache: bool = Field(
        default=False,
        alias="includeRemoteCache",
        title="Include remote cache",
        description="Also sync tags cached from remote registries such as Docker Hub.",
    )
    repositories: list[str] | None = Field(
        default=None,
        title="Repositories",
        description="Only sync tags from these Docker repositories. Default: all of them.",
    )


class DockerTagResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.DOCKER_TAG] = Field(
        title="JFrog Docker Tag",
        description="Docker image tags with their Xray issue counts.",
    )
    selector: DockerTagSelector = Field(
        title="Docker Tag Selector",
        description="Which Docker repositories to sync.",
    )


class ArtifactSelector(Selector):
    modified_since_days: int = Field(
        default=30,
        alias="modifiedSinceDays",
        ge=1,
        le=3650,
        title="Modified since days",
        description="Sync files deployed or modified in the last N days. Default is 30.",
    )
    repositories: list[str] | None = Field(
        default=None,
        title="Repositories",
        description=(
            "Only sync files from these repositories. Default: every local and "
            "federated repository except Docker ones, which the dockerTag kind covers."
        ),
    )


class ArtifactResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.ARTIFACT] = Field(
        title="JFrog Artifact",
        description="Files in Artifactory repositories.",
    )
    selector: ArtifactSelector = Field(
        title="Artifact Selector",
        description="Time window and which repositories to sync.",
    )


class VulnerabilitySelector(Selector):
    severities: list[Severity] = Field(
        default=["Critical", "High"],
        title="Severities",
        description=(
            "Only sync vulnerabilities of these severities. Leave this empty to "
            "sync every severity. Adding Medium and Low multiplies the number of entities."
        ),
    )
    repositories: list[str] | None = Field(
        default=None,
        title="Repositories",
        description="Docker repositories to read. Default: every local and federated Docker repository.",
    )


class VulnerabilityResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.VULNERABILITY] = Field(
        title="JFrog Vulnerability",
        description="Xray vulnerabilities, one per Docker tag and Xray issue.",
    )
    selector: VulnerabilitySelector = Field(
        title="Vulnerability Selector",
        description="Severities and repositories.",
    )


class JFrogPortAppConfig(PortAppConfig):
    resources: list[
        ProjectResourceConfig
        | RepositoryResourceConfig
        | BuildResourceConfig
        | DockerTagResourceConfig
        | ArtifactResourceConfig
        | VulnerabilityResourceConfig
    ] = Field(
        default_factory=list
    )  # type: ignore[assignment]


class JFrogIntegration(BaseIntegration):
    class AppConfigHandlerClass(APIPortAppConfig):
        CONFIG_CLASS = JFrogPortAppConfig
