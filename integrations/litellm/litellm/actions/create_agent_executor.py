from typing import Any

from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun

from litellm.actions.abstract_executor import AbstractLitellmExecutor, litellm_errors
from litellm.actions.utils import (
    EntityId,
    NonEmptyStr,
    config_object,
    resolve_requested_mcp_servers,
)
from litellm.core.exporters.agent.exporter import AGENTS_ENDPOINT
from litellm.helpers.exceptions import LitellmActionError

CREATING_STATUS_LABEL = "Creating agent"
CREATE_FAILED_STATUS_LABEL = "Creation failed"
CREATED_STATUS_LABEL = "Agent created"

# AgentConfig fields `config` may set. The action uses the integration's key,
# often the master key, so anyone allowed to run it acts with that key. Fields
# that grant access or carry credentials are left to a LiteLLM admin:
# object_permission (MCP servers go through the mcpServers input, which checks
# each one), access_group_ids, static_headers, extra_headers, identity, and
# kill_switch.
CONFIG_FIELDS = frozenset(
    {
        "litellm_params",
        "agent_card_params",
        "execution_mode",
        "enabled",
        "tpm_limit",
        "rpm_limit",
        "session_tpm_limit",
        "session_rpm_limit",
    }
)


class CreateAgentInputs(AbstractActionInput):
    name: NonEmptyStr
    url: str | None = None
    description: str | None = None
    # Port can send null for an optional input that was left empty.
    mcpServers: list[EntityId] | None = None
    config: dict[str, Any] | None = None

    @property
    def mcp_servers(self) -> list[str]:
        return self.mcpServers or []

    @property
    def extra(self) -> dict[str, Any]:
        return self.config or {}


def build_agent_body(
    inputs: CreateAgentInputs, mcp_servers: list[str] | None
) -> dict[str, Any]:
    """Build the `POST /v1/agents` body (AgentConfig on 1.113.1).

    `config` carries the AgentConfig fields in CONFIG_FIELDS, such as
    litellm_params or execution_mode. The named inputs win over the same keys
    in the card. The proxy fills in the rest of the agent card (version,
    protocol, input modes).
    """
    body = {**inputs.extra, "agent_name": inputs.name}
    card = {**config_object(inputs.extra, "agent_card_params"), "name": inputs.name}
    if inputs.url and inputs.url.strip():
        card["url"] = inputs.url.strip()
    if inputs.description and inputs.description.strip():
        card["description"] = inputs.description.strip()
    body["agent_card_params"] = card
    if mcp_servers is not None:
        body["object_permission"] = {"mcp_servers": mcp_servers}
    return body


def check_config_fields(config: dict[str, Any]) -> None:
    """Reject `config` fields this action does not set."""
    other = sorted(key for key in config if key not in CONFIG_FIELDS)
    if other:
        raise LitellmActionError(
            f"config cannot set {', '.join(other)}. It accepts "
            f"{', '.join(sorted(CONFIG_FIELDS))}. Use the mcpServers input for MCP "
            "servers, and change access or credentials in LiteLLM.",
            status_label="Invalid inputs",
        )
    config_object(config, "agent_card_params")
    config_object(config, "litellm_params")


class CreateAgentExecutor(AbstractLitellmExecutor):
    """Create a LiteLLM agent with `POST /v1/agents` and finish the run.

    A LiteLLM agent points at an agent server (the card `url`) that answers
    A2A requests; LiteLLM stores the agent and fronts that server.
    """

    ACTION_NAME = "create_agent"

    async def execute(self, run: IntegrationRun) -> None:
        inputs = CreateAgentInputs.from_execution_properties(run.execution_properties)
        check_config_fields(inputs.extra)
        requested = inputs.mcp_servers

        await ocean.port_client.post_run_log(
            run,
            f"Creating LiteLLM agent '{inputs.name}'",
            status_label=CREATING_STATUS_LABEL,
            should_raise=False,
        )

        # Only list MCP servers when some are requested, so a key that cannot
        # read them can still create an agent without any.
        lookup = await self.mcp_server_lookup() if requested else {}
        mcp_servers = (
            resolve_requested_mcp_servers(requested, lookup) if requested else None
        )

        with litellm_errors(
            f"Could not create LiteLLM agent '{inputs.name}'",
            CREATE_FAILED_STATUS_LABEL,
        ):
            agent = await self.client.send_api_request(
                AGENTS_ENDPOINT,
                method="POST",
                json_data=build_agent_body(inputs, mcp_servers),
            )
        agent_id = agent.get("agent_id") if isinstance(agent, dict) else None
        if not isinstance(agent_id, str) or not agent_id:
            raise LitellmActionError(
                f"LiteLLM did not return an agent_id after creating '{inputs.name}'. "
                "Check the agents list in LiteLLM before retrying, so the agent "
                "is not created twice.",
                status_label=CREATE_FAILED_STATUS_LABEL,
            )
        logger.info("Created LiteLLM agent {} for run {}", agent_id, run.id)

        await self.register_agent(agent, lookup, run)

        if isinstance(run, WorkflowNodeRun):
            # Lets a later workflow node, such as trigger_agent, use the new agent.
            agent_name = agent.get("agent_name")
            run.output.update(
                {
                    "agentId": agent_id,
                    "agentName": (
                        agent_name if isinstance(agent_name, str) else inputs.name
                    ),
                }
            )

        await ocean.port_client.report_run_completed(
            run,
            True,
            f"Created LiteLLM agent '{inputs.name}' with id {agent_id}",
            status_label=CREATED_STATUS_LABEL,
        )
