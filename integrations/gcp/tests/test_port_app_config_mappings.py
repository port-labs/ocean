import json
from functools import cache
from pathlib import Path
from typing import Any

import jq  # type: ignore
import pytest
import yaml  # type: ignore

INTEGRATION_ROOT = Path(__file__).parent.parent

# The agent kinds are opt-in, documented in examples/ the way iamPolicy and the
# Subscription kind are, so a customer copies them rather than receiving them. Only the
# project kind they relate to comes from the shipped default mapping.
EXAMPLE_MAPPINGS = INTEGRATION_ROOT / "examples" / "mappings.yaml"
DEFAULT_MAPPINGS = INTEGRATION_ROOT / ".port" / "resources" / "port-app-config.yaml"
EXAMPLE_BLUEPRINTS = INTEGRATION_ROOT / "examples" / "blueprints.json"
DEFAULT_BLUEPRINTS = INTEGRATION_ROOT / ".port" / "resources" / "blueprints.json"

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

# Given a skill through its environment rather than through a tool.
AGENT_WITH_SKILL: dict[str, Any] = {
    "name": "projects/308151239094/locations/global/agents/port-ocean-skill-link-probe",
    "id": "port-ocean-skill-link-probe",
    "created": "2026-12-20T05:07:55.420404Z",
    "updated": "2026-12-20T05:07:55.420404Z",
    "system_instruction": "Temporary test agent.",
    "base_environment": {
        "type": "remote",
        "network": {"allowlist": [{"domain": "*"}]},
        "sources": [
            {
                "type": "SKILL_REGISTRY",
                "source": "projects/external-a2a-agents/locations/us-central1/skills/port-ocean-skill-probe",
                "target": "/workspace/skills/s0",
            }
        ],
    },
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

# An agent with no tools at all. Both live agents have them, but tools are optional on
# the API and an expression that iterates a missing key raises, which drops the entity.
AGENT_WITHOUT_TOOLS: dict[str, Any] = {
    "name": "projects/308151239094/locations/global/agents/toolless",
    "id": "toolless",
    "system_instruction": "No tools.",
    "__project": PROJECT,
}

# Google's own catalog entry: no attributes, and so no pointer home.
REGISTRY_AGENT_GOOGLE: dict[str, Any] = {
    "name": "projects/308151239094/locations/global/agents/agentregistry-00000000-0000-0000-630f-070a9d06e171",
    "agentId": "urn:agent:googleapis.com:locations:global:workspaceagent:workspaceagent--a2a",
    "displayName": "Workspace Agent",
    "description": "A Workspace Agent powers AI-driven features across Google Workspace.",
    "location": "global",
    "version": "1.0",
    "protocols": [
        {
            "type": "A2A_AGENT",
            "protocolVersion": "0.3.0",
            "interfaces": [
                {
                    "url": "https://workspaceagent.googleapis.com/a2a",
                    "protocolBinding": "HTTP_JSON",
                }
            ],
        }
    ],
    "skills": [{"id": "create_presentation", "name": "create_presentation"}],
    "createTime": "2026-02-06T16:37:41.413148Z",
    "updateTime": "2026-02-06T16:37:41.413148Z",
    "__project": PROJECT,
}

# Registered by a Service: its RuntimeReference points at the service, not an agent.
REGISTRY_AGENT_VIA_SERVICE: dict[str, Any] = {
    "name": "projects/308151239094/locations/global/agents/agentregistry-00000000-0000-0000-f641-18802b00c35f",
    "agentId": "urn:agent:projects-308151239094:projects:308151239094:locations:global:agentregistry:services:port-catalogue-sample",
    "displayName": "Port catalogue sample A2A agent",
    "location": "global",
    "version": "0.1.0",
    "protocols": [{"type": "A2A_AGENT", "protocolVersion": "0.3.0", "interfaces": []}],
    "skills": [{"id": "root_agent"}, {"id": "root_agent-get_weather"}],
    "attributes": {
        "agentregistry.googleapis.com/system/RuntimeReference": {
            "uri": "//agentregistry.googleapis.com/projects/308151239094/locations/global/services/port-catalogue-sample"
        }
    },
    "createTime": "2026-12-16T21:17:54.363580Z",
    "updateTime": "2026-12-16T21:17:54.363580Z",
    "__project": PROJECT,
}

# Published automatically when a Vertex agent was activated: no protocols or skills, and
# a RuntimeReference pointing back at the agent it mirrors.
REGISTRY_AGENT_AUTO_PUBLISHED: dict[str, Any] = {
    "name": "projects/308151239094/locations/global/agents/agentregistry-00000000-0000-0000-65b7-4793beca8f0b",
    "agentId": "urn:agent:projects-308151239094:projects:308151239094:locations:global:aiplatform:agents:port-catalogue-sample-agent",
    "displayName": "port-catalogue-sample-agent",
    "location": "global",
    "attributes": {
        "agentregistry.googleapis.com/system/Framework": {
            "framework": "google-managed-agents"
        },
        "agentregistry.googleapis.com/system/RuntimeReference": {
            "uri": "//aiplatform.googleapis.com/projects/308151239094/locations/global/agents/port-catalogue-sample-agent"
        },
        "agentregistry.googleapis.com/system/RuntimeIdentity": {
            "principal": "principal://agents.global.org-182656965936.system.id.goog/resources/aiplatform"
        },
    },
    "createTime": "2026-12-16T21:04:11.485739Z",
    "updateTime": "2026-12-16T21:04:11.485739Z",
    "__project": PROJECT,
}

# Published when an engine was deployed, into the registry of the engine's own region.
REGISTRY_AGENT_FOR_RUNTIME: dict[str, Any] = {
    "name": "projects/308151239094/locations/us-east1/agents/agentregistry-00000000-0000-0000-a9ad-0e50c97197da",
    "agentId": "urn:agent:projects-308151239094:projects:308151239094:locations:us-east1:aiplatform:reasoningEngines:5956784563383435264",
    "displayName": "root_agent",
    "description": "An agent that can provide information about the weather and time.",
    "version": "0.1.0",
    "protocols": [{"type": "A2A_AGENT", "protocolVersion": "0.3.0", "interfaces": []}],
    "skills": [{"id": "root_agent"}, {"id": "root_agent-get_weather"}],
    "attributes": {
        "agentregistry.googleapis.com/system/RuntimeReference": {
            "uri": "//aiplatform.googleapis.com/projects/308151239094/locations/us-east1/reasoningEngines/5956784563383435264"
        },
        "agentregistry.googleapis.com/system/Framework": {"framework": "custom"},
    },
    "createTime": "2026-05-13T14:33:28.420275Z",
    "updateTime": "2026-05-13T14:33:28.420275Z",
    "__project": PROJECT,
}

MCP_SERVER: dict[str, Any] = {
    "name": "projects/308151239094/locations/global/mcpServers/agentregistry-00000000-0000-0000-deda-e21953cab17a",
    "displayName": "agentregistry.googleapis.com",
    "description": "MCP server which exposes AgentRegistry APIs.",
    "mcpServerId": "urn:mcp:googleapis.com:projects:308151239094:locations:global:agentregistry",
    "interfaces": [
        {
            "url": "https://agentregistry.googleapis.com/mcp",
            "protocolBinding": "JSONRPC",
        }
    ],
    "tools": [{"name": "list_agents"}, {"name": "get_agent"}],
    "createTime": "2026-05-13T13:48:02.504216Z",
    "updateTime": "2026-05-13T13:48:02.504216Z",
    "__project": PROJECT,
}

SESSION: dict[str, Any] = {
    "name": f"{RUNTIME_FROM_INLINE['name']}/sessions/2438748126488559616",
    "userId": "user-1",
    "createTime": "2026-12-19T10:00:00Z",
    "updateTime": "2026-12-19T10:00:05Z",
    "expireTime": "2027-12-19T10:00:00Z",
    "__project": PROJECT,
    "__engine": {"name": RUNTIME_FROM_INLINE["name"]},
}

SKILL: dict[str, Any] = {
    "name": "projects/308151239094/locations/us-central1/skills/port-ocean-skill-probe",
    "createTime": "2026-12-20T05:07:35.832699Z",
    "updateTime": "2026-12-20T05:07:51.881970Z",
    "displayName": "port-ocean-skill-probe",
    "description": "Temporary probe for the Port GCP integration",
    "state": "ACTIVE",
    "skillSource": "USER",
    "__project": PROJECT,
}

ENVIRONMENT: dict[str, Any] = {
    "name": f"{RUNTIME_FROM_GIT['name']}/sandboxEnvironments/1451081570269003776",
    "displayName": "port-ocean-sandbox-probe",
    "createTime": "2026-12-20T04:49:12.453699Z",
    "updateTime": "2026-12-20T04:49:12.453699Z",
    "state": "STATE_RUNNING",
    "spec": {"codeExecutionEnvironment": {}},
    "expireTime": "2026-12-20T05:46:52.399505Z",
    "__project": PROJECT,
    "__engine": {"name": RUNTIME_FROM_GIT["name"]},
}

POLICY: dict[str, Any] = {
    "name": "projects/308151239094/locations/global/semanticGovernancePolicies/no-deletes",
    "displayName": "No deletes",
    "agent": "projects/external-a2a-agents/locations/global/agents/agentregistry-00000000-0000-0000-65b7-4793beca8f0b",
    "mcpTools": [
        {
            "mcpServer": "projects/external-a2a-agents/locations/global/mcpServers/agentregistry-00000000-0000-0000-deda-e21953cab17a",
            "tools": ["delete_agent"],
        }
    ],
    "toolCallRule": {"expression": "false"},
    "dryRun": True,
    "createTime": "2026-12-21T10:00:00Z",
    "updateTime": "2026-12-21T10:00:00Z",
    "__project": PROJECT,
}

TASK: dict[str, Any] = {
    "name": "projects/308151239094/locations/global/tasks/weekly-report",
    "title": "Weekly report",
    "assignedAgent": "projects/external-a2a-agents/locations/global/agents/port-catalogue-sample-agent",
    "status": "COMPLETED",
    "scheduleState": "SCHEDULE_ACTIVE",
    "runCount": "3",
    "originSurface": "SLACK",
    "participants": [
        {"userId": "steerer-1", "role": "STEERER"},
        {"userId": "creator-1", "role": "CREATOR"},
    ],
    "parentTaskId": "projects/308151239094/locations/global/tasks/parent",
    "spec": {"budget": {"maxTotalTokens": "20000"}},
    "budgetConsumptionDetail": {
        "tokenConsumption": {"spent": "1500", "limit": "20000"}
    },
    "createTime": "2026-12-21T10:00:00Z",
    "statusUpdateTime": "2026-12-21T10:05:00Z",
    "__project": PROJECT,
}

AGENT_KINDS = (
    "aiplatform.googleapis.com/Agent",
    "aiplatform.googleapis.com/ReasoningEngine",
    "agentregistry.googleapis.com/Service",
    "gcpRegistryAgent",
    "gcpMcpServer",
    "gcpAgentSession",
    "gcpAgentSkill",
    "gcpAgentEnvironment",
    "gcpAgentPolicy",
    "gcpAgentTask",
)

PAYLOADS: dict[str, tuple[dict[str, Any], ...]] = {
    "aiplatform.googleapis.com/Agent": (
        AGENT,
        AGENT_NEVER_ACTIVATED,
        AGENT_WITHOUT_TOOLS,
        AGENT_WITH_SKILL,
    ),
    "aiplatform.googleapis.com/ReasoningEngine": (
        RUNTIME_FROM_GIT,
        RUNTIME_FROM_INLINE,
    ),
    "agentregistry.googleapis.com/Service": (SERVICE,),
    "gcpRegistryAgent": (
        REGISTRY_AGENT_GOOGLE,
        REGISTRY_AGENT_VIA_SERVICE,
        REGISTRY_AGENT_AUTO_PUBLISHED,
        REGISTRY_AGENT_FOR_RUNTIME,
    ),
    "gcpMcpServer": (MCP_SERVER,),
    "gcpAgentSession": (SESSION,),
    "gcpAgentSkill": (SKILL,),
    "gcpAgentEnvironment": (ENVIRONMENT,),
    "gcpAgentPolicy": (POLICY,),
    "gcpAgentTask": (
        TASK,
        {key: TASK[key] for key in ("name", "assignedAgent", "__project")},
    ),
}


@cache
def _resources() -> dict[str, dict[str, Any]]:
    """Every mapped kind, example and default alike, keyed by kind.

    Read once: the shipped files are what is under test, so re-parsing them per
    assertion would only make the suite slower.
    """
    return {
        resource["kind"]: resource
        for path in (EXAMPLE_MAPPINGS, DEFAULT_MAPPINGS)
        for resource in yaml.safe_load(path.read_text())["resources"]
    }


@cache
def _blueprints() -> dict[str, dict[str, Any]]:
    return {
        blueprint["identifier"]: blueprint
        for path in (EXAMPLE_BLUEPRINTS, DEFAULT_BLUEPRINTS)
        for blueprint in json.loads(path.read_text())
    }


def _mappings(kind: str) -> dict[str, Any]:
    resource = _resources().get(kind)
    if resource is None:
        raise AssertionError(
            f"{kind} is in neither the example nor the default mapping"
        )
    return resource["port"]["entity"]["mappings"]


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
    """An expression that raises yields no entity at all, and the delete phase then
    removes whatever the kind already had in Port."""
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


def test_an_agents_environment_sources_leave_inline_content_out() -> None:
    expression = _mappings("aiplatform.googleapis.com/Agent")["properties"][
        "environmentSources"
    ]
    environment = AGENT_WITH_SKILL["base_environment"]
    with_inline = {
        "base_environment": {
            **environment,
            "sources": [
                *environment["sources"],
                {"type": "INLINE", "content": "a secret", "target": "/workspace/f"},
            ],
        }
    }
    assert _apply(expression, with_inline) == [
        "SKILL_REGISTRY projects/external-a2a-agents/locations/us-central1/skills/port-ocean-skill-probe"
    ]
    assert _apply(expression, {"base_environment": "remote"}) == []
    assert _apply(expression, AGENT) == []


@pytest.mark.parametrize("source_type", ["SKILL_REGISTRY", "skill_registry"])
@pytest.mark.parametrize(
    "source",
    [
        "projects/external-a2a-agents/locations/us-central1/skills/port-ocean-skill-probe",
        SKILL["name"],
        f"{SKILL['name']}/revisions/1481990811094047854",
    ],
)
def test_an_agents_skill_relation_resolves_to_a_listed_skill(
    source: str, source_type: str
) -> None:
    """The agent API returns the type in the case it was sent in."""
    mappings = _mappings("aiplatform.googleapis.com/Agent")
    sources = [{"type": source_type, "source": source}] * 2
    agent = {**AGENT_WITH_SKILL, "base_environment": {"sources": sources}}
    assert _apply(mappings["relations"]["skills"], agent) == [
        _apply(_mappings("gcpAgentSkill")["identifier"], SKILL)
    ]


@pytest.mark.parametrize(
    "environment",
    [
        None,
        "remote",
        {"type": "remote"},
        {"sources": [{"type": "INLINE", "content": "text"}]},
        {"sources": [{"type": "GCS", "source": "gs://bucket/skills/one"}]},
        {
            "sources": [
                {
                    "type": "SKILL_REGISTRY",
                    "source": "projects/308151239094/locations/global/skills",
                }
            ]
        },
        {
            "sources": [
                {
                    "type": "SKILL_REGISTRY",
                    "source": "projects/another-project/locations/global/skills/one",
                }
            ]
        },
    ],
)
def test_an_environment_that_names_no_listed_skill_relates_to_none(
    environment: Any,
) -> None:
    """Port creates an empty entity for a relation target it was never sent."""
    expression = _mappings("aiplatform.googleapis.com/Agent")["relations"]["skills"]
    assert (
        _apply(expression, {"base_environment": environment, "__project": PROJECT})
        == []
    )


def test_an_mcp_servers_read_only_tools_are_the_ones_it_says_are() -> None:
    expression = _mappings("gcpMcpServer")["properties"]["readOnlyTools"]
    tools = [
        {"name": "list_agents", "annotations": {"readOnlyHint": True}},
        {"name": "delete_agent", "annotations": {"readOnlyHint": False}},
        {"name": "get_agent"},
    ]
    assert _apply(expression, {"tools": tools}) == ["list_agents"]
    assert _apply(expression, {}) == []


@pytest.mark.parametrize(
    ("kind", "field", "payload", "expected"),
    [
        (
            "aiplatform.googleapis.com/Agent",
            "ownerId",
            {"owner": {"id": "owner-1"}},
            "owner-1",
        ),
        (
            "gcpAgentSession",
            "labels",
            {"labels": {"team": "data"}},
            {"team": "data"},
        ),
    ],
)
def test_owner_and_labels_are_read_when_set_and_null_otherwise(
    kind: str, field: str, payload: dict[str, Any], expected: Any
) -> None:
    expression = _mappings(kind)["properties"][field]
    assert _apply(expression, payload) == expected
    assert _apply(expression, {}) is None


def test_a_global_agent_listed_in_a_regional_registry_is_one_entity() -> None:
    """Google lists its own global agents in every regional registry too, under a
    regional name, so each region read would otherwise add another entity for the
    same agent."""
    identifier = _mappings("gcpRegistryAgent")["identifier"]
    regional_copy = {
        **REGISTRY_AGENT_GOOGLE,
        "name": REGISTRY_AGENT_GOOGLE["name"].replace("/global/", "/us-east1/"),
    }
    hosted_elsewhere = {**REGISTRY_AGENT_GOOGLE, "location": "us-central1"}
    assert _apply(identifier, regional_copy) == REGISTRY_AGENT_GOOGLE["name"]
    assert _apply(identifier, REGISTRY_AGENT_FOR_RUNTIME) == (
        REGISTRY_AGENT_FOR_RUNTIME["name"]
    )
    assert _apply(identifier, hosted_elsewhere) == REGISTRY_AGENT_GOOGLE["name"]


def test_an_agents_teammates_are_read_only_when_google_returns_them() -> None:
    """Shaped from the API description: no agent in the test project returns the field,
    so a missing list stays null rather than claiming the agent may contact no one."""
    expression = _mappings("aiplatform.googleapis.com/Agent")["properties"][
        "allowedTeammates"
    ]
    teammates = {
        "allowedTeammates": {
            "teammates": [{"email": "a@example.com"}, {"gaiaId": "obfuscated-1"}]
        }
    }
    assert _apply(expression, teammates) == ["a@example.com", "obfuscated-1"]
    assert _apply(expression, {"allowedTeammates": {"teammates": []}}) == []
    assert _apply(expression, AGENT) is None


def test_a_runtimes_version_is_its_newest_revision_when_one_was_read() -> None:
    properties = _mappings("aiplatform.googleapis.com/ReasoningEngine")["properties"]
    runtime = {**RUNTIME_FROM_GIT, "__revision": {"id": "2", "state": "ACTIVE"}}
    assert _apply(properties["version"], runtime) == "2"
    assert _apply(properties["versionState"], runtime) == "ACTIVE"
    assert _apply(properties["version"], RUNTIME_FROM_GIT) is None


def test_a_policys_relations_resolve_to_the_listed_agent_and_mcp_server() -> None:
    """A policy names its agent and MCP server by project id, while both kinds are
    listed by project number."""
    mappings = _mappings("gcpAgentPolicy")
    registry_identifier = _mappings("gcpRegistryAgent")["identifier"]
    mcp_identifier = _mappings("gcpMcpServer")["identifier"]
    assert _apply(mappings["relations"]["registryAgent"], POLICY) == _apply(
        registry_identifier, REGISTRY_AGENT_AUTO_PUBLISHED
    )
    assert _apply(mappings["relations"]["mcpServers"], POLICY) == [
        _apply(mcp_identifier, MCP_SERVER)
    ]
    assert _apply(mappings["properties"]["tools"], POLICY) == ["delete_agent"]
    assert _apply(mappings["properties"]["dryRun"], POLICY) is True
    assert _apply(mappings["properties"]["dryRun"], {}) is False


def test_a_task_names_its_creator_counts_and_agent() -> None:
    mappings = _mappings("gcpAgentTask")
    properties = mappings["properties"]
    agent = {
        **AGENT,
        "name": "projects/308151239094/locations/global/agents/port-catalogue-sample-agent",
    }
    assert _apply(mappings["relations"]["agent"], TASK) == _apply(
        _mappings("aiplatform.googleapis.com/Agent")["identifier"], agent
    )
    assert _apply(properties["creatorId"], TASK) == "creator-1"
    assert _apply(properties["runCount"], TASK) == 3
    assert _apply(properties["tokensSpent"], TASK) == 1500
    assert _apply(properties["tokenLimit"], TASK) == 20000
    bare = {key: TASK[key] for key in ("name", "assignedAgent", "__project")}
    assert _apply(properties["creatorId"], bare) is None
    assert _apply(properties["runCount"], bare) is None
    assert _apply(properties["tokensSpent"], bare) is None
    assert _apply(mappings["title"], bare) == "weekly-report"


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


def test_an_agents_mcp_relation_resolves_to_a_listed_mcp_server() -> None:
    """The agent names its MCP tools by project id while the MCP server kind is listed by
    project number, so this is the relation a change of listing form breaks silently."""
    relation = _mappings("aiplatform.googleapis.com/Agent")["relations"]["mcpServers"]
    mcp_identifier = _mappings("gcpMcpServer")["identifier"]
    assert _apply(relation, AGENT) == [_apply(mcp_identifier, MCP_SERVER)]


@pytest.mark.parametrize("id_key", ["project_id", "projectId"])
def test_the_mcp_relation_reads_both_spellings_of_the_project_id(id_key: str) -> None:
    """The project sweep is cached for the whole run and parsed with whichever case style
    the kind that filled it asked for, so a camelCase sweep must not skip the rewrite.
    """
    agent = {
        **AGENT,
        "__project": {"name": PROJECT["name"], id_key: "external-a2a-agents"},
    }
    relation = _mappings("aiplatform.googleapis.com/Agent")["relations"]["mcpServers"]
    assert _apply(relation, agent) == [
        _apply(_mappings("gcpMcpServer")["identifier"], MCP_SERVER)
    ]


def test_an_mcp_reference_to_another_project_in_id_form_is_dropped() -> None:
    """Another project's number is not knowable from this payload, and the MCP server kind
    is listed by number, so an id-form reference matches nothing. Emitting it anyway would
    not leave the relation empty - `createMissingRelatedEntities` defaults true, so Port
    would create a second, empty MCP server beside the real one."""
    agent = {
        **AGENT,
        "tools": [
            {
                "type": "mcp_server",
                "name": "projects/other-project/locations/global/mcpServers/s1",
            }
        ],
    }
    relation = _mappings("aiplatform.googleapis.com/Agent")["relations"]["mcpServers"]
    assert _apply(relation, agent) == []


def test_an_mcp_reference_to_another_project_in_number_form_resolves() -> None:
    """The guard tests the form, not the project: another project's servers are listed by
    the same sweep, under the same number form, so such a reference is kept."""
    agent = {
        **AGENT,
        "tools": [
            {
                "type": "mcp_server",
                "name": "projects/999888777/locations/global/mcpServers/s1",
            }
        ],
    }
    relation = _mappings("aiplatform.googleapis.com/Agent")["relations"]["mcpServers"]
    assert _apply(relation, agent) == [
        "projects/999888777/locations/global/mcpServers/s1"
    ]


def test_an_agent_without_tools_maps_to_empty_rather_than_raising() -> None:
    mappings = _mappings("aiplatform.googleapis.com/Agent")
    assert _apply(mappings["properties"]["toolTypes"], AGENT_WITHOUT_TOOLS) == []
    assert _apply(mappings["relations"]["mcpServers"], AGENT_WITHOUT_TOOLS) == []


def test_a_registry_agent_points_home_at_whatever_published_it() -> None:
    """One RuntimeReference carries an agent, an engine or a service, so each relation has
    to fill only on its own target and stay null on the others."""
    relations = _mappings("gcpRegistryAgent")["relations"]
    targets: dict[str, tuple[dict[str, Any], str, dict[str, Any]]] = {
        "vertexAgent": (
            REGISTRY_AGENT_AUTO_PUBLISHED,
            "aiplatform.googleapis.com/Agent",
            AGENT,
        ),
        "agentRuntime": (
            REGISTRY_AGENT_FOR_RUNTIME,
            "aiplatform.googleapis.com/ReasoningEngine",
            RUNTIME_FROM_INLINE,
        ),
        "registryService": (
            REGISTRY_AGENT_VIA_SERVICE,
            "agentregistry.googleapis.com/Service",
            SERVICE,
        ),
    }
    for relation, (published, kind, target) in targets.items():
        assert _apply(relations[relation], published) == _apply(
            _mappings(kind)["identifier"], target
        )
        for other in PAYLOADS["gcpRegistryAgent"]:
            if other is not published:
                assert _apply(relations[relation], other) is None


def test_a_registry_agents_location_is_read_off_its_name_when_absent() -> None:
    expression = _mappings("gcpRegistryAgent")["properties"]["location"]
    assert "location" not in REGISTRY_AGENT_FOR_RUNTIME
    assert _apply(expression, REGISTRY_AGENT_FOR_RUNTIME) == "us-east1"
    assert _apply(expression, REGISTRY_AGENT_GOOGLE) == "global"


def test_googles_catalog_entries_are_told_apart_by_attributes() -> None:
    expression = _mappings("gcpRegistryAgent")["properties"]["isOrganizationOwned"]
    assert _apply(expression, REGISTRY_AGENT_GOOGLE) is False
    assert _apply(expression, REGISTRY_AGENT_VIA_SERVICE) is True
    assert _apply(expression, REGISTRY_AGENT_AUTO_PUBLISHED) is True


def test_an_auto_published_registry_agent_carries_no_protocols_or_skills() -> None:
    """The common case for a real agent, and the reason these cannot be required."""
    properties = _mappings("gcpRegistryAgent")["properties"]
    for name in ("protocolTypes", "endpointUrls", "skillIds"):
        assert _apply(properties[name], REGISTRY_AGENT_AUTO_PUBLISHED) == []
    assert _apply(properties["framework"], REGISTRY_AGENT_AUTO_PUBLISHED) == (
        "google-managed-agents"
    )


def test_every_example_mapping_names_a_blueprint_that_exists() -> None:
    """A mapping pointing at a blueprint nobody ships fails the way a broken relation
    does: no error, a stub entity, and a catalog that looks populated."""
    by_identifier = _blueprints()

    for resource in yaml.safe_load(EXAMPLE_MAPPINGS.read_text())["resources"]:
        mappings = resource["port"]["entity"]["mappings"]
        blueprint = mappings["blueprint"].strip("\"'")
        assert (
            blueprint in by_identifier
        ), f"{resource['kind']} maps to unknown blueprint {blueprint}"

        declared = set(by_identifier[blueprint].get("relations") or {})
        used = set(mappings.get("relations") or {})
        assert used <= declared, (
            f"{resource['kind']} maps relations {sorted(used - declared)} "
            f"that {blueprint} does not declare"
        )


def test_usage_properties_read_the_enrichment_and_null_without_it() -> None:
    """The usage flags default off, so the common case is no __usage key at all, which
    has to null rather than raise."""
    properties = _mappings("aiplatform.googleapis.com/ReasoningEngine")["properties"]
    enriched = {
        **RUNTIME_FROM_GIT,
        "__usage": {
            "requestCount": 5.0,
            "failedRequestCount": 2,
            "requestLatencyMs": 9.83,
            "inputTokens": 120,
            "outputTokens": 45,
            "models": ["gemini-flash-latest"],
        },
    }
    assert _apply(properties["requestCount"], enriched) == 5.0
    assert _apply(properties["failedRequestCount"], enriched) == 2
    assert _apply(properties["requestLatencyMs"], enriched) == 9.83
    assert _apply(properties["inputTokens"], enriched) == 120
    assert _apply(properties["models"], enriched) == ["gemini-flash-latest"]

    for name in ("requestCount", "failedRequestCount", "inputTokens", "models"):
        assert _apply(properties[name], RUNTIME_FROM_GIT) is None


def test_each_agent_kind_parses_into_its_own_resource_config() -> None:
    """`GCPResourceConfig` ends the union with an open `kind: str`, so a kind whose own
    config fails validation is silently absorbed by it and loses its selector. The three
    Cloud Asset kinds are meant to land there; the ones with selectors are not."""
    from gcp_core.overrides import GCPPortAppConfig

    config = GCPPortAppConfig(**yaml.safe_load(EXAMPLE_MAPPINGS.read_text()))
    by_kind = {resource.kind: type(resource).__name__ for resource in config.resources}

    assert by_kind["aiplatform.googleapis.com/ReasoningEngine"] == (
        "GCPAgentRuntimeResourceConfig"
    )
    assert by_kind["gcpRegistryAgent"] == "GCPRegistryAgentResourceConfig"
    assert by_kind["gcpMcpServer"] == "GCPMcpServerResourceConfig"
    assert by_kind["gcpAgentSession"] == "GCPAgentSessionResourceConfig"
    assert by_kind["gcpAgentSkill"] == "GCPAgentSkillResourceConfig"
    assert by_kind["gcpAgentEnvironment"] == "GCPAgentEnvironmentResourceConfig"

    # No selector of their own, so the generic Cloud Asset path is the right home.
    assert by_kind["aiplatform.googleapis.com/Agent"] == "GCPResourceConfig"
    assert by_kind["agentregistry.googleapis.com/Service"] == "GCPResourceConfig"


@pytest.mark.parametrize(
    "kind",
    [
        "aiplatform.googleapis.com/ReasoningEngine",
        "gcpRegistryAgent",
        "gcpAgentSession",
    ],
)
def test_the_agent_selectors_do_not_offer_a_case_style(kind: str) -> None:
    """None of these payloads is parsed with it, and the project stamped on them is."""
    from gcp_core.overrides import GCPPortAppConfig

    resource = {**_resources()[kind]}
    resource["selector"] = {"query": "true", "preserveApiResponseCaseStyle": True}
    (parsed,) = GCPPortAppConfig.parse_obj({"resources": [resource]}).resources
    assert type(parsed).__name__ != "GCPResourceConfig"
    assert not hasattr(parsed.selector, "preserve_api_response_case_style")


def test_a_runtime_without_env_vars_maps_without_raising() -> None:
    """deploymentSpec.env is optional. All three live engines carry it, but they came
    off one ADK deploy, and an expression that raises drops the whole runtime rather
    than just this property."""
    properties = _mappings("aiplatform.googleapis.com/ReasoningEngine")["properties"]
    no_env = {
        **RUNTIME_FROM_GIT,
        "spec": {"agentFramework": "custom", "deploymentSpec": {"minInstances": 1}},
    }
    assert _apply(properties["telemetryEnabled"], no_env) is False


def test_a_service_card_without_skills_maps_to_an_empty_list() -> None:
    """The registry agent's own skills expression is already guarded; the card's is the
    same shape and there is only one live service to generalise from."""
    properties = _mappings("agentregistry.googleapis.com/Service")["properties"]
    no_skills = {
        **SERVICE,
        "agentSpec": {"type": "A2A_AGENT_CARD", "content": {"version": "0.1.0"}},
    }
    assert _apply(properties["skills"], no_skills) == []


def test_an_mcp_server_without_tools_or_interfaces_maps_without_raising() -> None:
    """All 18 live servers are Google's own API wrappers, so they all carry both. A
    server published by the organization need not, and an expression that raises drops
    the entity, which the next sync then deletes."""
    properties = _mappings("gcpMcpServer")["properties"]
    bare = {
        "name": "projects/308151239094/locations/global/mcpServers/bare",
        "displayName": "bare",
        "__project": PROJECT,
    }
    assert _apply(properties["toolNames"], bare) == []
    assert _apply(properties["endpointUrls"], bare) == []
    assert _apply(properties["protocolBindings"], bare) == []


KMS_KEY = "projects/p/locations/us-east1/keyRings/r/cryptoKeys/k"
GATEWAYS = "projects/p/locations/us-east1/agentGateways"


def test_an_agents_optional_configuration_is_read_when_set() -> None:
    """No live agent sets these, so the payload follows the v1beta1 discovery document."""
    properties = _mappings("aiplatform.googleapis.com/Agent")["properties"]
    configured = {
        **AGENT,
        "agentIdentity": {"email": "agent@example.com"},
        "base_environment": "env-1",
        "encryptionSpec": {"kmsKeyName": KMS_KEY},
    }
    expected = {
        "agentEmail": "agent@example.com",
        "baseEnvironment": "env-1",
        "encryptionKey": KMS_KEY,
    }
    for name, value in expected.items():
        assert _apply(properties[name], configured) == value
        assert _apply(properties[name], AGENT) is None


@pytest.mark.parametrize("id_key", ["environment_id", "environmentId"])
def test_an_agents_base_environment_is_read_out_of_an_object(id_key: str) -> None:
    expression = _mappings("aiplatform.googleapis.com/Agent")["properties"][
        "baseEnvironment"
    ]
    agent = {**AGENT, "base_environment": {id_key: "env-1"}}
    assert _apply(expression, agent) == "env-1"


def test_a_runtimes_optional_configuration_is_read_when_set() -> None:
    """No live runtime sets these, so the payload follows the v1beta1 discovery document."""
    properties = _mappings("aiplatform.googleapis.com/ReasoningEngine")["properties"]
    configured = {
        **RUNTIME_FROM_GIT,
        "labels": {"team": "port"},
        "encryptionSpec": {"kmsKeyName": KMS_KEY},
        "spec": {
            "identityType": "AGENT_IDENTITY",
            "deploymentSpec": {
                "agentGatewayConfig": {
                    "clientToAgentConfig": {"agentGateway": f"{GATEWAYS}/in"},
                    "agentToAnywhereConfig": {"agentGateway": f"{GATEWAYS}/out"},
                }
            },
        },
    }
    expected = {
        "labels": {"team": "port"},
        "identityType": "AGENT_IDENTITY",
        "inboundGateway": f"{GATEWAYS}/in",
        "outboundGateway": f"{GATEWAYS}/out",
        "encryptionKey": KMS_KEY,
    }
    for name, value in expected.items():
        assert _apply(properties[name], configured) == value
        assert _apply(properties[name], RUNTIME_FROM_GIT) is None


@pytest.mark.parametrize("kind", AGENT_KINDS)
def test_every_mapped_property_is_declared_on_its_blueprint(kind: str) -> None:
    mappings = _mappings(kind)
    blueprint = _blueprints()[mappings["blueprint"].strip('"')]
    assert set(mappings["properties"]) <= set(blueprint["schema"]["properties"])


def test_a_session_relates_to_the_runtime_it_ran_on() -> None:
    runtime_identifier = _mappings("aiplatform.googleapis.com/ReasoningEngine")[
        "identifier"
    ]
    relation = _mappings("gcpAgentSession")["relations"]["agentRuntime"]
    assert _apply(relation, SESSION) == _apply(runtime_identifier, RUNTIME_FROM_INLINE)


def test_an_environment_relates_to_its_runtime_and_names_its_type() -> None:
    mappings = _mappings("gcpAgentEnvironment")
    runtime = _mappings("aiplatform.googleapis.com/ReasoningEngine")["identifier"]
    environment_type = mappings["properties"]["environmentType"]

    assert _apply(mappings["relations"]["agentRuntime"], ENVIRONMENT) == _apply(
        runtime, RUNTIME_FROM_GIT
    )
    assert _apply(environment_type, ENVIRONMENT) == "codeExecutionEnvironment"
    on_gke = {"spec": {"useGkeTd": True, "shellEnvironment": {}}}
    assert _apply(environment_type, on_gke) == "shellEnvironment"
    assert _apply(environment_type, {}) is None


def test_a_session_is_titled_by_its_id_unless_it_was_named() -> None:
    title = _mappings("gcpAgentSession")["title"]
    assert _apply(title, SESSION) == "2438748126488559616"
    assert _apply(title, {**SESSION, "displayName": "Refund"}) == "Refund"
