from pydantic.v1 import Field

from port_ocean.core.handlers.port_app_config.models import (
    PortAppConfig,
    ResourceConfig,
)


class LitellmPortAppConfig(PortAppConfig):
    resources: list[ResourceConfig] = Field(default_factory=list)
