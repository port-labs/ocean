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
    AGENT_COMPONENT = "copilot-studio-agent-component"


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


class AgentComponentSelector(Selector):
    component_types: list[int] = Field(
        default_factory=list,
        alias="componentTypes",
        title="Component types",
        description=(
            "Dataverse botcomponent `componenttype` values to sync (for example 16 for "
            "knowledge sources). Empty syncs every component type. See the "
            "`componenttype` choices in the botcomponent table reference: "
            "https://learn.microsoft.com/en-us/power-apps/developer/data-platform/reference/entities/botcomponent"
        ),
    )


class AgentComponentResourceConfig(ResourceConfig):
    kind: Literal["copilot-studio-agent-component"] = Field(
        title="Copilot Studio agent component",
        description=(
            "Component of a Copilot Studio agent (Dataverse botcomponent: topic, "
            "knowledge, action/tool) in each environment listed in "
            "copilotStudioEnvironmentUrls."
        ),
    )
    selector: AgentComponentSelector = Field(
        default_factory=lambda: AgentComponentSelector(query="true")
    )
