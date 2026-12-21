from gcp_core.helpers.ratelimiter.base import (
    ContainerType,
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


class AIPlatformAPI(ResourceBoundedSemaphore):
    service = "aiplatform.googleapis.com"


class QueryReasoningEngineRequestsPerMinutePerProject(AIPlatformAPI):
    quota_id = "QueryReasoningEngineRequestsPerMinutePerProjectPerRegion"
    container_type = ContainerType.PROJECT
    _default_quota = 180


class ReasoningEngineWriteRequestsPerMinutePerProject(AIPlatformAPI):
    quota_id = "ReasoningEngineWriteRequestsPerMinutePerProjectPerRegion"
    container_type = ContainerType.PROJECT
    _default_quota = 20


class A2AAgentPostRequestsPerMinutePerProject(AIPlatformAPI):
    quota_id = "A2AAgentPostRequestsPerMinutePerProjectPerRegion"
    container_type = ContainerType.PROJECT
    _default_quota = 60


class A2AAgentGetRequestsPerMinutePerProject(AIPlatformAPI):
    quota_id = "A2AAgentGetRequestsPerMinutePerProjectPerRegion"
    container_type = ContainerType.PROJECT
    _default_quota = 600
