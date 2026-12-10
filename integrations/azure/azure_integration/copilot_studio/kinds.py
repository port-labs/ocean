from enum import StrEnum
from typing import Literal

from port_ocean.core.handlers.port_app_config.models import ResourceConfig, Selector
from pydantic.v1 import Field


class ObjectKind(StrEnum):
    """Every Copilot Studio kind the Azure integration syncs. Kinds are added one PR at a time.

    Each kind also goes in ResourceKindsWithSpecialHandling (azure_integration/utils.py)
    so the generic ARM resync skips it.
    """

    ENVIRONMENT = "copilot-studio-environment"
    AGENT = "copilot-studio-agent"


class EnvironmentResourceConfig(ResourceConfig):
    kind: Literal["copilot-studio-environment"] = Field(
        title="Copilot Studio environment",
        description=(
            "Power Platform environment with a Dataverse database that can host "
            "Copilot Studio agents. Discovered through the Power Platform API, or "
            "read from copilotStudioEnvironmentUrls when that is set."
        ),
    )
    selector: Selector = Field(default_factory=lambda: Selector(query="true"))


class AgentResourceConfig(ResourceConfig):
    kind: Literal["copilot-studio-agent"] = Field(
        title="Copilot Studio agent",
        description=(
            "Copilot Studio agent (Dataverse bot) in each environment listed in "
            "copilotStudioEnvironmentUrls."
        ),
    )
    selector: Selector = Field(default_factory=lambda: Selector(query="true"))
