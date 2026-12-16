from enum import StrEnum
from typing import Literal

from pydantic.v1 import BaseModel, Field, validator
from port_ocean.core.handlers.port_app_config.models import (
    ResourceConfig,
    Selector,
)

from azure_integration.foundry.core.options import EndpointScope

FOUNDRY_ARM_PROJECT_KIND = "Microsoft.CognitiveServices/accounts/projects"
DEFAULT_FOUNDRY_ARM_API_VERSION = "2025-06-01"


class ObjectKind(StrEnum):
    FOUNDRY_PROJECT = FOUNDRY_ARM_PROJECT_KIND
    FOUNDRY_AGENT = "foundry-agent"
    FOUNDRY_MODEL_DEPLOYMENT = "foundry-model-deployment"
    FOUNDRY_CONVERSATION = "foundry-conversation"
    FOUNDRY_RESPONSE = "foundry-response"
    FOUNDRY_MEMORY_STORE = "foundry-memory-store"
    FOUNDRY_SKILL = "foundry-skill"
    FOUNDRY_TOOLBOX = "foundry-toolbox"


class FoundryProjectFilters(BaseModel):
    api_version: str = Field(
        default=DEFAULT_FOUNDRY_ARM_API_VERSION,
        alias="apiVersion",
        title="API Version",
        description="ARM API version used when discovering Foundry projects.",
    )
    regions: list[str] = Field(
        default_factory=list,
        alias="regions",
        title="Regions",
        description=(
            "ARM location names (e.g. eastus). Empty = all projects. Filters which "
            "projects are queried for this kind."
        ),
    )


class FoundryProjectSelector(Selector):
    api_version: str = Field(
        default=DEFAULT_FOUNDRY_ARM_API_VERSION,
        alias="apiVersion",
        title="API Version",
        description="ARM API version used when querying Foundry projects.",
    )


class FoundrySelector(Selector):
    api_version: str = Field(
        default="v1",
        alias="apiVersion",
        title="Foundry API Version",
        description=(
            "Data-plane API version for Foundry project APIs (agents, deployments, "
            "conversations, responses, memory stores, skills, toolboxes)."
        ),
    )
    project: FoundryProjectFilters = Field(
        default_factory=FoundryProjectFilters,
        title="Project discovery",
        description="ARM filters used when discovering Foundry projects for this kind.",
    )


class FoundryProjectResourceConfig(ResourceConfig):
    kind: Literal["Microsoft.CognitiveServices/accounts/projects"] = Field(
        title="Foundry project (ARM)",
        description="Azure AI Foundry project discovered via ARM Cognitive Services accounts/projects.",
    )
    selector: FoundryProjectSelector = Field(
        default_factory=lambda: FoundryProjectSelector(query="true"),
    )


class AgentSelector(FoundrySelector):
    include_versions: bool = Field(
        default=False,
        alias="includeVersions",
        title="Include versions",
        description=(
            "Fetch full agent version history as __versions (additional API calls per "
            "agent). Use with itemsToParse on .__versions; parent .id is the agent "
            'identifier (e.g. identifier: .id + "/" + (.item.version | tostring)).'
        ),
    )
    enrich_toolbox: bool = Field(
        default=False,
        alias="enrichToolbox",
        title="Enrich from toolbox",
        description=(
            "When true, agents whose MCP tools reference a Foundry toolbox get "
            "that toolbox's extra fields (__skillNames, __mcpUrls, __a2aSubagents). "
            "Off by default."
        ),
    )


class AgentResourceConfig(ResourceConfig):
    kind: Literal["foundry-agent"] = Field(
        title="Foundry agent",
        description="Microsoft Foundry agent from the project Agent Control Plane.",
    )
    selector: AgentSelector = Field(
        default_factory=lambda: AgentSelector(query="true"),
    )


class ModelDeploymentResourceConfig(ResourceConfig):
    kind: Literal["foundry-model-deployment"] = Field(
        title="Foundry model deployment",
        description="Model deployment visible to a Foundry project (project data-plane).",
    )
    selector: FoundrySelector = Field(
        default_factory=lambda: FoundrySelector(query="true"),
    )


class FoundryEndpointScopedSelector(FoundrySelector):
    endpoint_scopes: list[EndpointScope] = Field(
        default=[EndpointScope.AGENT],
        alias="endpointScopes",
        min_items=1,
        title="Endpoint scopes",
        description=(
            "Which Foundry list APIs to query. "
            "`agent` uses agents/{id}/endpoint/protocols/openai/... (default). "
            "`project` uses openai/v1/... . "
            "Pass both to list from each store (separate APIs, separate ids)."
        ),
    )

    @validator("endpoint_scopes", always=True)
    def endpoint_scopes_must_be_unique(
        cls, value: list[EndpointScope]
    ) -> list[EndpointScope]:
        if len(value) != len(set(value)):
            duplicates = sorted({item for item in value if value.count(item) > 1})
            raise ValueError(
                "endpointScopes must not contain duplicate values — "
                f"found duplicates: {duplicates}"
            )
        return value


class ConversationSelector(FoundryEndpointScopedSelector):
    since_days: int = Field(
        default=30,
        ge=1,
        le=30,
        alias="sinceDays",
        title="Since (days)",
        description=(
            "How far back to list conversations when syncing (1–30). Azure Foundry "
            "typically retains conversation/response state for about 30 days; values "
            "above that do not recover older threads. Stops pagination once older "
            "conversations appear (combined with the incremental cursor)."
        ),
    )
    include_latest_response: bool = Field(
        default=True,
        alias="includeLatestResponse",
        title="Include latest response",
        description=(
            "Fetch the newest Foundry response per conversation as __latestResponse "
            "(one additional API call per conversation). Reflects only the latest "
            "response by created_at, not an aggregate over in-flight responses. "
            "Map status with .__latestResponse.status."
        ),
    )


class ConversationResourceConfig(ResourceConfig):
    kind: Literal["foundry-conversation"] = Field(
        title="Foundry conversation",
        description=(
            "OpenAI conversation threads (metadata only; not full message "
            "transcripts). Listed via selector.endpointScopes (default agent "
            "protocol). Scoped to the integration Azure identity. Conversation "
            "state in Azure is short-lived (~30 days)."
        ),
    )
    selector: ConversationSelector = Field(
        default_factory=lambda: ConversationSelector(query="true"),
    )


class ResponseSelector(FoundryEndpointScopedSelector):
    since_days: int = Field(
        default=30,
        ge=1,
        le=30,
        alias="sinceDays",
        title="Since (days)",
        description=(
            "How far back to list responses (1–30). Azure Foundry typically "
            "retains response data for about 30 days. Combined with the incremental "
            "cursor when stopping pagination."
        ),
    )


class ResponseResourceConfig(ResourceConfig):
    kind: Literal["foundry-response"] = Field(
        title="Foundry response",
        description=(
            "Foundry Responses API runs (usage, status, optional conversation "
            "relation). Listed via selector.endpointScopes (default agent "
            "protocol). Scoped to the integration Azure identity. Response objects "
            "are retained for a limited period (~30 days), not indefinitely."
        ),
    )
    selector: ResponseSelector = Field(
        default_factory=lambda: ResponseSelector(query="true"),
    )


class MemoryStoreResourceConfig(ResourceConfig):
    kind: Literal["foundry-memory-store"] = Field(
        title="Foundry memory store",
        description="Persistent memory store for Foundry agents in a project.",
    )
    selector: FoundrySelector = Field(
        default_factory=lambda: FoundrySelector(query="true"),
    )


class SkillResourceConfig(ResourceConfig):
    kind: Literal["foundry-skill"] = Field(
        title="Foundry skill",
        description="Reusable skill definition in a Foundry project.",
    )
    selector: FoundrySelector = Field(
        default_factory=lambda: FoundrySelector(query="true"),
    )


class ToolboxResourceConfig(ResourceConfig):
    kind: Literal["foundry-toolbox"] = Field(
        title="Foundry toolbox",
        description=(
            "Toolbox bundling tools and skills in a Foundry project, including A2A "
            "sub-agent connection metadata."
        ),
    )
    selector: FoundrySelector = Field(
        default_factory=lambda: FoundrySelector(query="true"),
    )
