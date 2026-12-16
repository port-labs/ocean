from urllib.parse import quote

from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun
from pydantic import Field

from litellm.actions.abstract_executor import AbstractLitellmExecutor, litellm_errors
from litellm.actions.utils import (
    EntityId,
    entity_id_or_none,
    resolve_requested_mcp_servers,
)
from litellm.core.exporters.agent.exporter import AGENTS_ENDPOINT
from litellm.helpers.exceptions import LitellmActionError

ASSIGNING_STATUS_LABEL = "Assigning servers"
ASSIGN_FAILED_STATUS_LABEL = "Assign failed"
ASSIGNED_STATUS_LABEL = "Servers assigned"
UNCHANGED_STATUS_LABEL = "Already assigned"


def agent_endpoint(agent_id: str) -> str:
    return f"{AGENTS_ENDPOINT}/{quote(agent_id, safe='')}"


class AssignMcpServersInputs(AbstractActionInput):
    agentId: EntityId
    mcpServers: list[EntityId] = Field(min_length=1)


def current_mcp_servers(agent: object) -> list[str]:
    permission = agent.get("object_permission") if isinstance(agent, dict) else None
    servers = permission.get("mcp_servers") if isinstance(permission, dict) else None
    if servers is None:
        return []
    if not isinstance(servers, list) or not all(
        isinstance(server, str) for server in servers
    ):
        raise LitellmActionError(
            "LiteLLM returned the agent's MCP servers in an unexpected shape, so "
            "they were left unchanged.",
            status_label=ASSIGN_FAILED_STATUS_LABEL,
        )
    return servers


def set_output(
    run: IntegrationRun,
    agent_id: str,
    requested: list[str],
    assigned_before: list[str],
    added: list[str],
) -> None:
    """Give later workflow nodes the outcome; every server is a server_id."""
    if not isinstance(run, WorkflowNodeRun):
        return
    run.output.update(
        {
            "agentId": agent_id,
            "added": added,
            "alreadyAssigned": [s for s in requested if s in assigned_before],
            "mcpServers": list(dict.fromkeys([*assigned_before, *added])),
        }
    )


class AssignMcpServersExecutor(AbstractLitellmExecutor):
    """Give a LiteLLM agent access to more MCP servers.

    Sets `object_permission.mcp_servers` with `PATCH /v1/agents/{agent_id}`.
    The patch replaces that list, so the action reads the agent first and
    sends its current servers plus the new ones. Servers already on the agent
    are kept exactly as stored.
    """

    ACTION_NAME = "assign_mcp_servers"

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        # Two runs on one agent would each read the list and then overwrite the
        # other's change, so runs for the same agent go one at a time.
        # A workflow can pass the agent entity, so read its identifier the same
        # way the input model does.
        return entity_id_or_none(run.execution_properties.get("agentId"))

    async def execute(self, run: IntegrationRun) -> None:
        inputs = AssignMcpServersInputs.from_execution_properties(
            run.execution_properties
        )
        await ocean.port_client.post_run_log(
            run,
            f"Assigning MCP servers {', '.join(inputs.mcpServers)} to LiteLLM "
            f"agent {inputs.agentId}",
            status_label=ASSIGNING_STATUS_LABEL,
            should_raise=False,
        )

        lookup = await self.mcp_server_lookup()
        requested = resolve_requested_mcp_servers(inputs.mcpServers, lookup)

        endpoint = agent_endpoint(inputs.agentId)
        with litellm_errors(
            f"Could not read LiteLLM agent {inputs.agentId}",
            ASSIGN_FAILED_STATUS_LABEL,
        ):
            agent = await self.client.send_api_request(endpoint)
        current = current_mcp_servers(agent)
        # A stored reference can be an alias or name, so compare by server_id.
        assigned = [lookup.get(reference, reference) for reference in current]
        added = [server_id for server_id in requested if server_id not in assigned]

        if not added:
            set_output(run, inputs.agentId, requested, assigned, added)
            await ocean.port_client.report_run_completed(
                run,
                True,
                f"LiteLLM agent {inputs.agentId} already has every requested MCP "
                "server, so nothing changed.",
                status_label=UNCHANGED_STATUS_LABEL,
            )
            return

        with litellm_errors(
            f"Could not update the MCP servers of LiteLLM agent {inputs.agentId}",
            ASSIGN_FAILED_STATUS_LABEL,
        ):
            updated = await self.client.send_api_request(
                endpoint,
                method="PATCH",
                json_data={"object_permission": {"mcp_servers": [*current, *added]}},
            )
        logger.info(
            "Assigned {} MCP servers to LiteLLM agent {} for run {}",
            len(added),
            inputs.agentId,
            run.id,
        )

        if isinstance(updated, dict):
            await self.register_agent(updated, lookup, run)
        set_output(run, inputs.agentId, requested, assigned, added)

        await ocean.port_client.report_run_completed(
            run,
            True,
            f"Assigned MCP servers {', '.join(added)} to LiteLLM agent "
            f"{inputs.agentId}.",
            status_label=ASSIGNED_STATUS_LABEL,
        )
