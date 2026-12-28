from typing import ClassVar, Literal


from port_ocean.core.handlers.port_app_config.models import (
    PortAppConfig,
    ResourceConfig,
    Selector,
)
from pydantic.v1 import Field, BaseModel


class GCPCloudResourceSelector(Selector):
    resource_kinds: list[str] = Field(
        alias="resourceKinds",
        min_items=1,
        title="Resource Kinds",
        description="List of GCP resource kinds to fetch via the Cloud Resource API.",
    )


class GCPCloudResourceConfig(ResourceConfig):
    probe_permissions: ClassVar[tuple[str, ...]] = (
        "cloudasset.assets.searchAllResources",
    )
    kind: Literal["cloudResource"] = Field(
        title="GCP Cloud Resource",
        description="GCP cloud resource kind.",
    )
    selector: GCPCloudResourceSelector = Field(
        title="Cloud Resource Selector",
        description="Selector for the GCP cloud resource.",
    )


class GCPIamPolicySelector(Selector):
    asset_types: list[str] = Field(
        alias="assetTypes",
        min_items=1,
        title="Asset Types",
        description="GCP asset types whose IAM allow-policy bindings to fetch, e.g. iam.googleapis.com/ServiceAccount. Required on purpose: the API treats it as optional and searches every asset type when it is omitted, which fans out one entity per member grant across the whole project.",
    )
    policy_query: str | None = Field(
        default=None,
        alias="policyQuery",
        title="Policy Query",
        description="Server-side IAM policy filter, e.g. memberTypes:serviceAccount. Setting this turns off live events for the resource, because a feed delivers the whole policy and the grants it filters out would be ingested live and then removed by the next resync. See https://cloud.google.com/asset-inventory/docs/searching-iam-policies",
    )


class GCPIamPolicyResourceConfig(ResourceConfig):
    probe_permissions: ClassVar[tuple[str, ...]] = (
        "cloudasset.assets.searchAllIamPolicies",
    )
    kind: Literal["iamPolicy"] = Field(
        title="GCP IAM Policy",
        description="GCP IAM allow-policy bindings kind.",
    )
    selector: GCPIamPolicySelector = Field(
        title="IAM Policy Selector",
        description="Selector for the GCP IAM allow-policy bindings.",
    )


class GCPResourceSelector(Selector):
    preserve_api_response_case_style: bool | None = Field(
        default=None,
        alias="preserveApiResponseCaseStyle",
        title="Preserve API Response Case Style",
        description=(
            "Controls whether to preserve the Google Cloud API's original field format instead of using protobuf's default snake case. "
            "When False (default): Uses protobuf's default snake_case format (existing behavior). "
            "When True: Preserves the specific API's original format (e.g., camelCase for PubSub). "
            "If not set, defaults to False to maintain existing behavior (snake_case for all APIs)."
            "Note that this setting does not affect resources fetched from the cloud asset API"
        ),
    )


class GCPTopicResourceConfig(ResourceConfig):
    probe_permissions: ClassVar[tuple[str, ...]] = ("pubsub.topics.list",)
    kind: Literal["pubsub.googleapis.com/Topic"] = Field(
        title="GCP PubSub Topic",
        description="GCP PubSub Topic resource kind.",
    )
    selector: GCPResourceSelector = Field(
        title="Topic Selector",
        description="Selector for the GCP PubSub Topic resource.",
    )


class GCPSubscriptionResourceConfig(ResourceConfig):
    probe_permissions: ClassVar[tuple[str, ...]] = ("pubsub.subscriptions.list",)
    kind: Literal["pubsub.googleapis.com/Subscription"] = Field(
        title="GCP PubSub Subscription",
        description="GCP PubSub Subscription resource kind.",
    )
    selector: GCPResourceSelector = Field(
        title="Subscription Selector",
        description="Selector for the GCP PubSub Subscription resource.",
    )


class GCPProjectResourceConfig(ResourceConfig):
    probe_permissions: ClassVar[tuple[str, ...]] = ("resourcemanager.projects.get",)
    kind: Literal["cloudresourcemanager.googleapis.com/Project"] = Field(
        title="GCP Project",
        description="GCP Project resource kind.",
    )
    selector: GCPResourceSelector = Field(
        title="Project Selector",
        description="Selector for the GCP Project resource.",
    )


class GCPOrganizationResourceConfig(ResourceConfig):
    probe_permissions: ClassVar[tuple[str, ...]] = (
        "resourcemanager.organizations.get",
    )
    kind: Literal["cloudresourcemanager.googleapis.com/Organization"] = Field(
        title="GCP Organization",
        description="GCP Organization resource kind.",
    )
    selector: GCPResourceSelector = Field(
        title="Organization Selector",
        description="Selector for the GCP Organization resource.",
    )


class GCPFolderResourceConfig(ResourceConfig):
    probe_permissions: ClassVar[tuple[str, ...]] = ("resourcemanager.folders.get",)
    kind: Literal["cloudresourcemanager.googleapis.com/Folder"] = Field(
        title="GCP Folder",
        description="GCP Folder resource kind.",
    )
    selector: GCPResourceSelector = Field(
        title="Folder Selector",
        description="Selector for the GCP Folder resource.",
    )


class GCPAgentRuntimeSelector(Selector):
    include_request_metrics: bool = Field(
        default=False,
        alias="includeRequestMetrics",
        title="Include Request Metrics",
        description="Add request counts, failed request counts and mean latency from Cloud Monitoring. Costs two API calls per project regardless of how many agents there are, on every full resync and on an incremental one for each changed project, and needs monitoring.timeSeries.list, which the documented runtime roles do not grant. Filled on a resync: a live event carries no usage, and enriching inside the 90s webhook budget risks dropping the update itself.",
    )
    include_token_usage: bool = Field(
        default=False,
        alias="includeTokenUsage",
        title="Include Token Usage",
        description="Add input and output token counts and the models used, from Cloud Trace, which is the only place GCP records them. Reads every trace in the lookback window, so the cost follows how often the agents were called rather than how many exist. Paid on every full resync and on an incremental one for each changed project. Needs cloudtrace.traces.list. Filled on a resync: a live event carries no usage, and enriching inside the 90s webhook budget risks dropping the update itself.",
    )
    include_revisions: bool = Field(
        default=False,
        alias="includeRevisions",
        title="Include Revisions",
        description="Add the newest revision number and its state (ACTIVE or ARCHIVED). Costs one API call per runtime on every full resync and on an incremental one for each changed project, and needs aiplatform.reasoningEngineRuntimeRevisions.list, which the Vertex AI Viewer role grants. Filled on a resync: a live event carries no revision.",
    )
    usage_lookback_hours: int = Field(
        default=24,
        alias="usageLookbackHours",
        ge=1,
        le=720,
        title="Usage Lookback Hours",
        description="How far back request metrics and token usage are summed. Longer windows read more traces. The ceiling is 30 days, Cloud Trace's default retention.",
    )


class GCPAgentRuntimeResourceConfig(ResourceConfig):
    probe_permissions: ClassVar[tuple[str, ...]] = (
        "cloudasset.assets.searchAllResources",
    )
    kind: Literal["aiplatform.googleapis.com/ReasoningEngine"] = Field(
        title="GCP Agent Runtime",
        description="Agent deployed to Vertex AI Agent Runtime, read through Cloud Asset Inventory.",
    )
    selector: GCPAgentRuntimeSelector = Field(
        title="Agent Runtime Selector",
        description="Selector for the GCP Agent Runtime resource.",
    )


class GCPAgentRegistrySelector(Selector):
    filter: str | None = Field(
        default=None,
        title="Filter",
        description='Server-side filter passed to the Agent Registry listing, e.g. NOT agentId:"googleapis.com" for agents or NOT mcpServerId:"googleapis.com" for MCP servers to leave out Google\'s own entries. A term with an unknown field is rejected with a 400, a field without an operator matches nothing, and a bare word is a text search. Unset sends no filter and lists the whole collection.',
    )
    locations: list[str] = Field(
        default=["global"],
        min_items=1,
        title="Locations",
        description="Agent Registry locations to read, e.g. us-east1. An agent deployed to a region is registered in that region and is absent from global, so name every region agents run in. Each location adds at least one API call per project.",
    )


class GCPRegistryAgentResourceConfig(ResourceConfig):
    probe_permissions: ClassVar[tuple[str, ...]] = ("agentregistry.agents.list",)
    kind: Literal["gcpRegistryAgent"] = Field(
        title="GCP Agent Registry Agent",
        description="Agent published to the GCP Agent Registry. Mostly Google's own catalog: an entry the organization published carries an attributes field, which Google's own entries do not.",
    )
    selector: GCPAgentRegistrySelector = Field(
        title="Registry Agent Selector",
        description="Selector for the GCP Agent Registry agent resource.",
    )


class GCPMcpServerResourceConfig(ResourceConfig):
    probe_permissions: ClassVar[tuple[str, ...]] = ("agentregistry.mcpServers.list",)
    kind: Literal["gcpMcpServer"] = Field(
        title="GCP MCP Server",
        description="MCP server published to the GCP Agent Registry. The collection is mostly Google's own servers, whose mcpServerId starts with urn:mcp:googleapis.com:.",
    )
    selector: GCPAgentRegistrySelector = Field(
        title="MCP Server Selector",
        description="Selector for the GCP Agent Registry MCP server resource.",
    )


class GCPAgentSessionSelector(Selector):
    filter: str | None = Field(
        default=None,
        title="Filter",
        description='Server-side filter passed to the session listing, e.g. user_id="123". Supports display_name, user_id and labels; sessions cannot be filtered by date. Unset sends no filter and lists every session that has not expired.',
    )


class GCPAgentSessionResourceConfig(ResourceConfig):
    probe_permissions: ClassVar[tuple[str, ...]] = (
        "cloudasset.assets.searchAllResources",
        "aiplatform.sessions.list",
    )
    kind: Literal["gcpAgentSession"] = Field(
        title="GCP Agent Session",
        description="Session of an agent deployed to Vertex AI Agent Runtime. Costs at least one API call per agent runtime on every resync.",
    )
    selector: GCPAgentSessionSelector = Field(
        title="Agent Session Selector",
        description="Selector for the GCP Agent Session resource.",
    )


class GCPAgentSkillSelector(Selector):
    locations: list[str] = Field(
        default=["global"],
        min_items=1,
        title="Locations",
        description="Vertex AI locations to read skills from, e.g. us-central1. A skill exists only in the location it was created in, and Vertex AI offers skills in some regions only: naming a region without them fails the resync, which then deletes no stale entity of any kind. Each location adds at least one API call per project.",
    )


class GCPAgentSkillResourceConfig(ResourceConfig):
    probe_permissions: ClassVar[tuple[str, ...]] = ("aiplatform.skills.list",)
    kind: Literal["gcpAgentSkill"] = Field(
        title="GCP Agent Skill",
        description="Vertex AI skill, the kind an agent mounts into its environment. The Agent Registry keeps a separate list of skills, which agents cannot mount and this kind does not read.",
    )
    selector: GCPAgentSkillSelector = Field(
        title="Agent Skill Selector",
        description="Selector for the GCP Agent Skill resource.",
    )


class GCPAgentEnvironmentSelector(Selector):
    filter: str | None = Field(
        default=None,
        title="Filter",
        description='Server-side filter passed to the environment listing, e.g. state="STATE_RUNNING". Supports display_name, labels, create_time, update_time and state; any other field is rejected with a 400. Unset sends no filter and lists every environment.',
    )


class GCPAgentEnvironmentResourceConfig(ResourceConfig):
    probe_permissions: ClassVar[tuple[str, ...]] = (
        "cloudasset.assets.searchAllResources",
        "aiplatform.sandboxEnvironments.list",
    )
    kind: Literal["gcpAgentEnvironment"] = Field(
        title="GCP Agent Environment",
        description="Sandbox an agent deployed to Vertex AI Agent Runtime runs code in. Short-lived, so a resync shows the ones that exist while it runs. Costs at least one API call per agent runtime on every resync.",
    )
    selector: GCPAgentEnvironmentSelector = Field(
        title="Agent Environment Selector",
        description="Selector for the GCP Agent Environment resource.",
    )


class GCPAgentPolicySelector(Selector):
    locations: list[str] = Field(
        default=["global"],
        min_items=1,
        title="Locations",
        description="Vertex AI locations to read guardrail policies from, e.g. us-central1. A policy exists only in the location it was created in. Each location adds at least one API call per project.",
    )


class GCPAgentPolicyResourceConfig(ResourceConfig):
    probe_permissions: ClassVar[tuple[str, ...]] = (
        "aiplatform.semanticGovernancePolicies.list",
    )
    kind: Literal["gcpAgentPolicy"] = Field(
        title="GCP Agent Policy",
        description="Vertex AI guardrail policy on an Agent Registry agent: a CEL rule that allows or blocks calls to one MCP tool, or a natural language constraint.",
    )
    selector: GCPAgentPolicySelector = Field(
        title="Agent Policy Selector",
        description="Selector for the GCP Agent Policy resource.",
    )


class GCPAgentTaskSelector(Selector):
    filter: str | None = Field(
        default=None,
        title="Filter",
        description="Server-side filter passed to the task listing, e.g. status=WORKING. Supports status, labels, parent_task, root_task_id and agent_type, combined with AND or OR. A misspelt value is rejected with a 400; a misspelt field name is not. Unset sends no filter and lists every task.",
    )


class GCPAgentTaskResourceConfig(ResourceConfig):
    probe_permissions: ClassVar[tuple[str, ...]] = (
        "cloudasset.assets.searchAllResources",
        "aiplatform.tasks.list",
    )
    kind: Literal["gcpAgentTask"] = Field(
        title="GCP Agent Task",
        description="A piece of work a Vertex AI agent runs, given to it by its owner (for example in Gemini Enterprise), by a schedule, or by the agent itself as a subtask. Needs aiplatform.tasks.list, which the Security Reviewer role grants and the Viewer role does not.",
    )
    selector: GCPAgentTaskSelector = Field(
        title="Agent Task Selector",
        description="Selector for the GCP Agent Task resource.",
    )


class GCPResourceConfig(ResourceConfig):
    probe_permissions: ClassVar[tuple[str, ...]] = (
        "cloudasset.assets.searchAllResources",
    )
    kind: str = Field(
        title="Custom Kind",
        description="Use this to map GCP resources supported by the <a target='_blank' href='https://docs.cloud.google.com/asset-inventory/docs/asset-types'>GCP Asset Inventory API</a> by setting the kind name to the full resource type.\n\nExample: compute.googleapis.com/Instance",
    )
    selector: GCPResourceSelector = Field(
        title="Selector",
        description="Selector for the custom GCP resource.",
    )


class GCPCloudFunctionSelector(Selector):
    function_url: str = Field(
        alias="functionUrl",
        title="Function URL",
        description="URL of the HTTP endpoint implementing the cloud-function sync protocol (e.g. a Cloud Run service).",
    )
    resource: str = Field(
        title="Resource",
        description="Resource name forwarded to the cloud function endpoint so it can route internally (e.g. 'employees').",
    )


class GCPCloudFunctionResourceConfig(ResourceConfig):
    kind: Literal["gcpCloudFunction"] = Field(
        title="GCP Cloud Function",
        description="GCP cloud-function sync protocol resource kind.",
    )
    selector: GCPCloudFunctionSelector = Field(
        title="Cloud Function Selector",
        description="Selector for a resource served by the cloud-function sync protocol.",
    )


class GCPPortAppConfig(PortAppConfig):
    allow_custom_kinds: ClassVar[bool] = True

    resources: list[
        GCPCloudResourceConfig
        | GCPTopicResourceConfig
        | GCPSubscriptionResourceConfig
        | GCPProjectResourceConfig
        | GCPOrganizationResourceConfig
        | GCPFolderResourceConfig
        | GCPCloudFunctionResourceConfig
        | GCPIamPolicyResourceConfig
        | GCPAgentRuntimeResourceConfig
        | GCPRegistryAgentResourceConfig
        | GCPMcpServerResourceConfig
        | GCPAgentSessionResourceConfig
        | GCPAgentSkillResourceConfig
        | GCPAgentEnvironmentResourceConfig
        | GCPAgentPolicyResourceConfig
        | GCPAgentTaskResourceConfig
        | GCPResourceConfig
    ] = Field(
        title="Resources",
        description="Configuration of resources to be synchronized by this app.",
        default_factory=list,
    )  # type: ignore[assignment]


class ProtoConfig(BaseModel):
    preserving_proto_field_name: bool | None = None
