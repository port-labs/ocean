from typing import Any
from pydantic import ConfigDict, Field
from aws.core.modeling.resource_models import (
    BaseAWSPropertiesModel,
    ResourceModel,
    ResourceRequestModel,
)


class LaunchTemplateProperties(BaseAWSPropertiesModel):
    model_config = ConfigDict(extra="allow")
    LaunchTemplateId: str = Field(default_factory=str)
    LaunchTemplateName: str | None = None
    DefaultVersionNumber: int | None = None
    LatestVersionNumber: int | None = None
    CreateTime: Any | None = None
    CreatedBy: str | None = None
    Tags: list[dict[str, Any]] | None = None


class LaunchTemplate(ResourceModel[LaunchTemplateProperties]):
    Type: str = "AWS::EC2::LaunchTemplate"
    Properties: LaunchTemplateProperties = Field(
        default_factory=LaunchTemplateProperties
    )


class SingleLaunchTemplateRequest(ResourceRequestModel):
    launch_template_id: str = Field(..., description="The launch template ID")


class PaginatedLaunchTemplateRequest(ResourceRequestModel):
    pass
