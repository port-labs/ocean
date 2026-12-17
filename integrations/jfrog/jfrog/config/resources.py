from typing import Literal

from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from pydantic.v1 import Field

from jfrog.config.selectors import (
    JFrogArtifactSelector,
    JFrogProjectSelector,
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


class JFrogArtifactResourceConfig(ResourceConfig):
    kind: Literal[ObjectKind.ARTIFACT] = Field(
        title="JFrog Artifact",
        description="Files in Artifactory repositories.",
    )
    selector: JFrogArtifactSelector = Field(
        title="Artifact Selector",
        description="Time window and which repositories to sync.",
    )
