from typing import ClassVar, Literal

from port_ocean.core.handlers.port_app_config.models import (
    ResourceConfig,
    PortAppConfig,
    Selector,
)
from pydantic.v1 import Field, validator

from azure_integration.copilot_studio.kinds import (
    AgentComponentResourceConfig,
)
from azure_integration.copilot_studio.kinds import (
    AgentResourceConfig as CopilotStudioAgentResourceConfig,
)
from azure_integration.copilot_studio.kinds import (
    EnvironmentResourceConfig,
)
from azure_integration.foundry.kinds import (
    AgentResourceConfig,
    ConversationResourceConfig,
    FoundryProjectResourceConfig,
    MemoryStoreResourceConfig,
    ModelDeploymentResourceConfig,
    ResponseResourceConfig,
    SkillResourceConfig,
    ToolboxResourceConfig,
)


class AzureSpecificKindSelector(Selector):
    api_version: str = Field(
        alias="apiVersion",
        title="API Version",
        description="The Azure API version to use when querying this resource kind.",
    )


class AzureCloudResourceSelector(Selector):
    resource_kinds: dict[str, str] = Field(
        alias="resourceKinds",
        title="Resource Kinds",
        description="Map of Azure resource kinds to their API versions.",
        minProperties=1,
    )

    @validator("resource_kinds")
    def validate_resource_kinds_min_size(cls, v: dict[str, str]) -> dict[str, str]:
        if len(v) < 1:
            raise ValueError("resourceKinds must have at least one item")
        return v


class AzureCustomKindResourceConfig(ResourceConfig):
    kind: str = Field(
        title="Custom Kind",
        description="Use this to map Azure resources by setting the kind name to the Azure resource type exactly as it appears in the <a target='_blank' href='https://learn.microsoft.com/en-us/rest/api/azure/'>Azure REST API</a> reference.\n\nExample: Microsoft.Storage/storageAccounts",
    )
    selector: AzureSpecificKindSelector = Field(
        title="Selector",
        description="Selector for the Azure resource.",
    )


class AzureCloudResourceConfig(ResourceConfig):
    kind: Literal["cloudResource"] = Field(
        title="Azure Cloud Resource",
        description="Azure cloud resource kind.",
    )
    selector: AzureCloudResourceSelector = Field(
        title="Cloud Resource Selector",
        description="Selector for the Azure cloud resource.",
    )


class AzureResourceGroupResourceConfig(ResourceConfig):
    kind: Literal["Microsoft.Resources/resourceGroups"] = Field(
        title="Azure Resource Group",
        description="Azure resource group resource kind.",
    )
    selector: AzureSpecificKindSelector = Field(
        title="Resource Group Selector",
        description="Selector for the Azure resource group resource.",
    )


class AzureSubscriptionResourceConfig(ResourceConfig):
    kind: Literal["subscription"] = Field(
        title="Azure Subscription",
        description="Azure subscription resource kind.",
    )
    selector: AzureSpecificKindSelector = Field(
        title="Subscription Selector",
        description="Selector for the Azure subscription resource.",
    )


class AzurePortAppConfig(PortAppConfig):
    allow_custom_kinds: ClassVar[bool] = True

    resources: list[
        AzureResourceGroupResourceConfig
        | AzureSubscriptionResourceConfig
        | AzureCloudResourceConfig
        | AzureCustomKindResourceConfig
        | FoundryProjectResourceConfig
        | AgentResourceConfig
        | ModelDeploymentResourceConfig
        | ConversationResourceConfig
        | ResponseResourceConfig
        | MemoryStoreResourceConfig
        | SkillResourceConfig
        | ToolboxResourceConfig
        | EnvironmentResourceConfig
        | CopilotStudioAgentResourceConfig
        | AgentComponentResourceConfig
    ] = Field(
        default_factory=list
    )  # type: ignore
