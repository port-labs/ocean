from pathlib import Path
from typing import Any

import jq  # type: ignore
import pytest
import yaml  # type: ignore

CONFIG_PATH = (
    Path(__file__).parent.parent / ".port" / "resources" / "port-app-config.yaml"
)

PROJECT: dict[str, Any] = {
    "name": "projects/308151239094",
    "project_id": "external-a2a-agents",
}

# Captured from searchAllResources with readMask=* against external-a2a-agents.
# The Agent payload mixes snake_case and camelCase keys exactly as Cloud Asset returns them.
AGENT: dict[str, Any] = {
    "name": "projects/308151239094/locations/global/agents/port-catalogue-sample-agent",
    "id": "port-catalogue-sample-agent",
    "created": "2026-12-16T21:04:01.203077Z",
    "updated": "2026-12-16T21:04:07.995923Z",
    "system_instruction": "You answer questions about the data warehouse using BigQuery.",
    "tools": [
        {"type": "google_search"},
        {"type": "code_execution"},
        {
            "type": "mcp_server",
            "name": "projects/external-a2a-agents/locations/global/mcpServers/agentregistry-00000000-0000-0000-deda-e21953cab17a",
        },
    ],
    "description": "Reference sample for the Port GCP agent catalogue",
    "base_agent": "antigravity-preview-05-2026",
    "metadata": {"purpose": "catalogue-sample"},
    "status": {"state": "ACTIVE"},
    "observabilityConfig": {"observabilityEnabled": True},
    "modelConfig": {"model": "publishers/google/models/gemini-2.5-flash"},
    "__project": PROJECT,
}

# An agent that was never activated: no modelConfig, status, observabilityConfig or metadata.
AGENT_NEVER_ACTIVATED: dict[str, Any] = {
    "name": "projects/308151239094/locations/global/agents/port-ocean-mcp-relation-probe",
    "id": "port-ocean-mcp-relation-probe",
    "created": "2026-12-16T18:17:49.389452Z",
    "updated": "2026-12-16T18:17:49.389452Z",
    "system_instruction": "Temporary test agent.",
    "tools": [{"type": "mcp_server"}],
    "description": "Probe for the gcpAgent mcpServers relation",
    "base_agent": "antigravity-preview-05-2026",
    "__project": PROJECT,
}

RUNTIME_FROM_GIT: dict[str, Any] = {
    "name": "projects/308151239094/locations/us-east1/reasoningEngines/684115035290599424",
    "displayName": "port-catalogue-sample-runtime",
    "description": "Deployed from a public Git repository as a Port catalogue fixture",
    "spec": {
        "agentFramework": "google-adk",
        "effectiveIdentity": "service-308151239094@gcp-sa-aiplatform-re.iam.gserviceaccount.com",
        "deploymentSpec": {
            "env": [
                {"name": "GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY", "value": "true"}
            ]
        },
        "sourceCodeSpec": {
            "pythonSpec": {
                "version": "3.12",
                "entrypointModule": "app.agent_runtime_app",
            },
            "gitSource": {
                "url": "https://github.com/jasonnwakaeze-debug/port-gcp-agent-sample",
                "revision": "main",
            },
        },
    },
    "createTime": "2026-12-16T21:46:55.832961Z",
    "updateTime": "2026-12-16T21:48:22.513762Z",
    "__project": PROJECT,
}

# Deployed from an uploaded package rather than a repository: no gitSource.
RUNTIME_FROM_INLINE: dict[str, Any] = {
    "name": "projects/308151239094/locations/us-east1/reasoningEngines/5956784563383435264",
    "displayName": "test-a2a-agent",
    "spec": {
        "agentFramework": "custom",
        "deploymentSpec": {
            "env": [
                {"name": "NUM_WORKERS", "value": "1"},
                {"name": "GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY", "value": "true"},
            ]
        },
        "sourceCodeSpec": {
            "pythonSpec": {
                "version": "3.12",
                "entrypointModule": "app.agent_runtime_app",
            },
            "inlineSource": {},
        },
    },
    "createTime": "2026-05-13T14:27:58.074842Z",
    "updateTime": "2026-05-13T16:37:00.144311Z",
    "__project": PROJECT,
}

SERVICE: dict[str, Any] = {
    "name": "projects/external-a2a-agents/locations/global/services/port-catalogue-sample",
    "displayName": "Port catalogue sample A2A agent",
    "description": "Service registering a real A2A agent into the registry",
    "agentSpec": {
        "type": "A2A_AGENT_CARD",
        "content": {
            "name": "Port catalogue sample A2A agent",
            "version": "0.1.0",
            "protocolVersion": "0.3.0",
            "preferredTransport": "HTTP+JSON",
            "url": "https://us-east1-aiplatform.googleapis.com/v1beta1/projects/308151239094/locations/us-east1/reasoningEngines/5956784563383435264",
            "defaultInputModes": ["text/plain"],
            "defaultOutputModes": ["text/plain"],
            "capabilities": {"streaming": False},
            "skills": [
                {"id": "root_agent", "name": "model"},
                {"id": "root_agent-get_weather", "name": "get_weather"},
                {"id": "root_agent-get_current_time", "name": "get_current_time"},
                {"id": "root_agent-request_user_input", "name": "request_user_input"},
            ],
        },
    },
    "registryResource": "projects/308151239094/locations/global/agents/agentregistry-00000000-0000-0000-f641-18802b00c35f",
    "createTime": "2026-12-16T21:17:53.397376642Z",
    "updateTime": "2026-12-16T21:17:54.579713214Z",
    "__project": PROJECT,
}

AGENT_KINDS = (
    "aiplatform.googleapis.com/Agent",
    "aiplatform.googleapis.com/ReasoningEngine",
    "agentregistry.googleapis.com/Service",
)

PAYLOADS: dict[str, tuple[dict[str, Any], ...]] = {
    "aiplatform.googleapis.com/Agent": (AGENT, AGENT_NEVER_ACTIVATED),
    "aiplatform.googleapis.com/ReasoningEngine": (
        RUNTIME_FROM_GIT,
        RUNTIME_FROM_INLINE,
    ),
    "agentregistry.googleapis.com/Service": (SERVICE,),
}


def _mappings(kind: str) -> dict[str, Any]:
    config = yaml.safe_load(CONFIG_PATH.read_text())
    for resource in config["resources"]:
        if resource["kind"] == kind:
            return resource["port"]["entity"]["mappings"]
    raise AssertionError(f"{kind} is not in the shipped default mapping")


def _apply(expression: str, data: dict[str, Any]) -> Any:
    return jq.compile(expression).input_value(data).first()


def _expressions(mappings: dict[str, Any]) -> list[str]:
    return [
        mappings["identifier"],
        mappings["title"],
        *mappings["properties"].values(),
        *mappings.get("relations", {}).values(),
    ]


@pytest.mark.parametrize("kind", AGENT_KINDS)
def test_every_expression_runs_against_the_real_payload(kind: str) -> None:
    """A mapping expression that raises yields no entity at all, so the delete phase
    removes whatever the kind already had in Port. Every expression has to survive both
    the fully populated payload and the sparse one."""
    for expression in _expressions(_mappings(kind)):
        for payload in PAYLOADS[kind]:
            _apply(expression, payload)


@pytest.mark.parametrize("kind", AGENT_KINDS)
def test_the_project_relation_matches_the_project_kind_identifier(kind: str) -> None:
    """The relation target has to be the string the project kind emits as its own
    identifier, not merely project-shaped. Asserting the shape instead of the target is
    how a relation ends up pointing at a placeholder entity."""
    project_identifier = _mappings("cloudresourcemanager.googleapis.com/Project")[
        "identifier"
    ]
    relation = _mappings(kind)["relations"]["project"]
    for payload in PAYLOADS[kind]:
        assert _apply(relation, payload) == _apply(
            project_identifier, payload["__project"]
        )


def test_an_agents_tool_types_are_read_off_the_tools_array() -> None:
    mappings = _mappings("aiplatform.googleapis.com/Agent")
    assert _apply(mappings["properties"]["toolTypes"], AGENT) == [
        "google_search",
        "code_execution",
        "mcp_server",
    ]
    assert _apply(mappings["properties"]["model"], AGENT) == (
        "publishers/google/models/gemini-2.5-flash"
    )
    assert _apply(mappings["properties"]["status"], AGENT) == "ACTIVE"


def test_a_never_activated_agent_nulls_the_fields_it_lacks() -> None:
    """Cloud Asset omits modelConfig, status and observabilityConfig until an agent is
    activated, so these have to null rather than raise."""
    properties = _mappings("aiplatform.googleapis.com/Agent")["properties"]
    for name in ("model", "status", "observabilityEnabled", "metadata"):
        assert _apply(properties[name], AGENT_NEVER_ACTIVATED) is None
    assert _apply(properties["toolTypes"], AGENT_NEVER_ACTIVATED) == ["mcp_server"]


def test_a_runtimes_repository_is_read_only_when_it_was_deployed_from_one() -> None:
    properties = _mappings("aiplatform.googleapis.com/ReasoningEngine")["properties"]
    assert _apply(properties["repositoryUrl"], RUNTIME_FROM_GIT) == (
        "https://github.com/jasonnwakaeze-debug/port-gcp-agent-sample"
    )
    assert _apply(properties["repositoryRevision"], RUNTIME_FROM_GIT) == "main"
    assert _apply(properties["repositoryUrl"], RUNTIME_FROM_INLINE) is None


def test_a_runtimes_telemetry_flag_is_found_anywhere_in_its_env() -> None:
    """The flag is one entry of an unordered env list, so the expression must select it
    by name rather than by position."""
    properties = _mappings("aiplatform.googleapis.com/ReasoningEngine")["properties"]
    assert _apply(properties["telemetryEnabled"], RUNTIME_FROM_GIT) is True
    assert _apply(properties["telemetryEnabled"], RUNTIME_FROM_INLINE) is True


def test_a_runtimes_location_comes_from_its_resource_name() -> None:
    properties = _mappings("aiplatform.googleapis.com/ReasoningEngine")["properties"]
    assert _apply(properties["location"], RUNTIME_FROM_GIT) == "us-east1"


def test_a_services_skills_are_the_ids_of_its_agent_card() -> None:
    properties = _mappings("agentregistry.googleapis.com/Service")["properties"]
    assert _apply(properties["skills"], SERVICE) == [
        "root_agent",
        "root_agent-get_weather",
        "root_agent-get_current_time",
        "root_agent-request_user_input",
    ]
    assert _apply(properties["streamingSupported"], SERVICE) is False
