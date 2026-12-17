from typing import Literal

from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from pydantic.v1 import Field

from jfrog.config.selectors import (
    JFrogArtifactSelector,
    JFrogBuildSelector,
    JFrogDockerTagSelector,
    JFrogProjectSelector,
    JFrogVulnerabilitySelector,
)
from jfrog.kinds import ObjectKind


class JFrogProjectResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.PROJECT] = Field(
        title="JFrog Project",
        description="JFrog projects.",
    )
    selector: JFrogProjectSelector = Field(
        title="Project Selector",
        description="Optional enrichments.",
    )


class JFrogRepositoryResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.REPOSITORY] = Field(
        title="JFrog Repository",
        description="Local, remote, virtual and federated repositories.",
    )


class JFrogBuildResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.BUILD] = Field(
        title="JFrog Build",
        description="Builds, one per build name, with their latest run and promotion.",
    )
    selector: JFrogBuildSelector = Field(
        title="Build Selector",
        description="Time window and optional enrichments.",
    )


class JFrogDockerTagResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.DOCKER_TAG] = Field(
        title="JFrog Docker Tag",
        description="Docker image tags with their Xray issue counts.",
    )
    selector: JFrogDockerTagSelector = Field(
        title="Docker Tag Selector",
        description="Which Docker repositories to sync.",
    )


class JFrogArtifactResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.ARTIFACT] = Field(
        title="JFrog Artifact",
        description="Files in Artifactory repositories.",
    )
    selector: JFrogArtifactSelector = Field(
        title="Artifact Selector",
        description="Time window and which repositories to sync.",
    )


class JFrogVulnerabilityResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.VULNERABILITY] = Field(
        title="JFrog Vulnerability",
        description="Xray vulnerabilities, one per Docker tag and Xray issue.",
    )
    selector: JFrogVulnerabilitySelector = Field(
        title="Vulnerability Selector",
        description="Severities and repositories.",
    )
