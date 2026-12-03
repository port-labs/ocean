from typing import Any
from pydantic import ConfigDict, Field
from aws.core.modeling.resource_models import (
    BaseAWSPropertiesModel,
    ResourceModel,
    ResourceRequestModel,
)


class LoadBalancerProperties(BaseAWSPropertiesModel):
    model_config = ConfigDict(extra="allow")
    LoadBalancerArn: str = Field(default_factory=str)
    LoadBalancerName: str = Field(default_factory=str)
    DNSName: str | None = None
    CanonicalHostedZoneId: str | None = None
    CreatedTime: Any | None = None
    Scheme: str | None = None
    VpcId: str | None = None
    State: dict[str, Any] | None = None
    Type: str | None = None
    AvailabilityZones: list[dict[str, Any]] | None = None
    SecurityGroups: list[str] | None = None
    IpAddressType: str | None = None
    Tags: list[dict[str, Any]] | None = None


class LoadBalancer(ResourceModel[LoadBalancerProperties]):
    Type: str = "AWS::ElasticLoadBalancingV2::LoadBalancer"
    Properties: LoadBalancerProperties = Field(default_factory=LoadBalancerProperties)


class SingleLoadBalancerRequest(ResourceRequestModel):
    load_balancer_arn: str = Field(..., description="The load balancer ARN")


class PaginatedLoadBalancerRequest(ResourceRequestModel):
    pass
