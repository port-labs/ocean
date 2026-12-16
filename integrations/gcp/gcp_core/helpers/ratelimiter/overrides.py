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


class AgentRegistryAPI(ResourceBoundedSemaphore):
    service = "agentregistry.googleapis.com"


class AiPlatformAPI(ResourceBoundedSemaphore):
    service = "aiplatform.googleapis.com"


class SearchAllResourcesQpmPerProject(CloudAssetAPI):
    quota_id = "apiSearchAllResourcesQpmPerProject"
    container_type = ContainerType.PROJECT


class PubSubAdministratorPerMinutePerProject(PubSubAPI):
    quota_id = "administratorPerMinutePerProject"
    container_type = ContainerType.PROJECT


class ProjectGetRequestsPerMinutePerProject(CloudResourceManagerAPI):
    quota_id = "ProjectV3GetRequestsPerMinutePerProject"
    container_type = ContainerType.PROJECT


class AgentRegistryGlobalRequestsPerMinute(AgentRegistryAPI):
    """Every Agent Registry call the integration makes is a global one, and they all
    draw on this bucket. Skills are the exception - they have their own below."""

    quota_id = "GlobalRequestsPerMinute"
    container_type = ContainerType.PROJECT


class AgentRegistryGlobalSkillReadsPerMinute(AgentRegistryAPI):
    """Skill reads are metered separately from the rest of the API, so the skill kind
    would otherwise pace itself against a budget it does not spend."""

    quota_id = "GlobalSkillReadOnlyRequestsPerMinute"
    container_type = ContainerType.PROJECT


class AiPlatformNonRegionalResourceManagementRequests(AiPlatformAPI):
    """Agent Platform exposes no quota for listing agents. Its listing is a CRUD call
    on a non-regional resource, which is this bucket - half the size of Agent
    Registry's and shared with every other non-regional CRUD call in the project."""

    quota_id = "NonRegionalResourceManagementRequests"
    container_type = ContainerType.PROJECT
