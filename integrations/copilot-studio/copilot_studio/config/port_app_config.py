from port_ocean.core.handlers.port_app_config.models import (
    PortAppConfig,
    ResourceConfig,
)
from pydantic.v1 import Field


class CopilotStudioPortAppConfig(PortAppConfig):
    resources: list[ResourceConfig] = Field(
        default_factory=list,
        title="Resources",
        description="The Copilot Studio resources to sync into Port.",
    )
