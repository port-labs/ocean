from port_ocean.core.handlers.port_app_config.models import PortAppConfig
from pydantic.v1 import Field

from jfrog.config.resources import (
    JFrogArtifactResourceConfig,
    JFrogBuildResourceConfig,
    JFrogDockerTagResourceConfig,
    JFrogProjectResourceConfig,
    JFrogRepositoryResourceConfig,
    JFrogVulnerabilityResourceConfig,
)


class JFrogPortAppConfig(PortAppConfig):
    resources: list[
        JFrogProjectResourceConfig
        | JFrogRepositoryResourceConfig
        | JFrogBuildResourceConfig
        | JFrogDockerTagResourceConfig
        | JFrogArtifactResourceConfig
        | JFrogVulnerabilityResourceConfig
    ] = Field(
        default_factory=list
    )  # type: ignore[assignment]
