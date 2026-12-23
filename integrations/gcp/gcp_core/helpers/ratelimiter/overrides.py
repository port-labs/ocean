from gcp_core.helpers.ratelimiter.base import (
    ContainerType,
    GCPResourceRateLimiter,
    ResourceBoundedSemaphore,
)


class CloudAssetAPI(ResourceBoundedSemaphore):
    service = "cloudasset.googleapis.com"


class PubSubAPI(ResourceBoundedSemaphore):
    service = "pubsub.googleapis.com"


class CloudResourceManagerAPI(ResourceBoundedSemaphore):
    service = "cloudresourcemanager.googleapis.com"


class SearchAllResourcesQpmPerProject(CloudAssetAPI):
    quota_id = "apiSearchAllResourcesQpmPerProject"
    container_type = ContainerType.PROJECT


class PubSubAdministratorPerMinutePerProject(PubSubAPI):
    quota_id = "administratorPerMinutePerProject"
    container_type = ContainerType.PROJECT


class ProjectGetRequestsPerMinutePerProject(CloudResourceManagerAPI):
    quota_id = "ProjectV3GetRequestsPerMinutePerProject"
    container_type = ContainerType.PROJECT


class AIPlatformAPI(GCPResourceRateLimiter):
    """Agent actions reach one API with two limits that differ by an order of magnitude, so the
    quota is chosen per endpoint. Not a `ResourceBoundedSemaphore`: the actions query one agent a
    run and have no fan-out to bound.
    """

    service = "aiplatform.googleapis.com"
    container_type = ContainerType.PROJECT


class A2AAgentPostRequestsPerMinutePerRegion(AIPlatformAPI):
    quota_id = "A2AAgentPostRequestsPerMinutePerProjectPerRegion"
    _default_quota = 60


class QueryReasoningEngineRequestsPerMinutePerRegion(AIPlatformAPI):
    quota_id = "QueryReasoningEngineRequestsPerMinutePerProjectPerRegion"
    _default_quota = 180
