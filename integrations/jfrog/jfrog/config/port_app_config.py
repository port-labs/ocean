from port_ocean.core.handlers.port_app_config.models import PortAppConfig
from pydantic.v1 import Field

from jfrog.config.resources import (
    JFrogArtifactResourceConfig,
    JFrogProjectResourceConfig,
    JFrogRepositoryResourceConfig,
)


class JFrogPortAppConfig(PortAppConfig):
    resources: list[
        JFrogProjectResourceConfig
        | JFrogRepositoryResourceConfig
        | JFrogArtifactResourceConfig
    ] = Field(
        default_factory=list
    )  # type: ignore[assignment]
