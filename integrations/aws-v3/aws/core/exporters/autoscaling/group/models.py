from typing import Any

from pydantic import ConfigDict, Field

from aws.core.modeling.resource_models import (
    BaseAWSPropertiesModel,
    ResourceModel,
    ResourceRequestModel,
)


class AutoScalingGroupProperties(BaseAWSPropertiesModel):
    model_config = ConfigDict(extra="allow")
    AutoScalingGroupName: str = Field(default_factory=str)
    AutoScalingGroupARN: str | None = None
    LaunchConfigurationName: str | None = None
    LaunchTemplate: dict[str, Any] | None = None
    MixedInstancesPolicy: dict[str, Any] | None = None
    MinSize: int | None = None
    MaxSize: int | None = None
    DesiredCapacity: int | None = None
    HealthCheckType: str | None = None
    HealthCheckGracePeriod: int | None = None
    Instances: list[dict[str, Any]] | None = None
    AvailabilityZones: list[str] | None = None
    VPCZoneIdentifier: list[str] | None = None
    TargetGroupARNs: list[str] | None = None
    LoadBalancerNames: list[str] | None = None
    Status: str | None = None
    CreatedTime: Any | None = None
    Tags: list[dict[str, Any]] | None = None


class AutoScalingGroup(ResourceModel[AutoScalingGroupProperties]):
    Type: str = "AWS::AutoScaling::AutoScalingGroup"
    Properties: AutoScalingGroupProperties = Field(
        default_factory=AutoScalingGroupProperties
    )


class SingleAutoScalingGroupRequest(ResourceRequestModel):
    auto_scaling_group_name: str = Field(..., description="The Auto Scaling Group name")


class PaginatedAutoScalingGroupRequest(ResourceRequestModel):
    pass
