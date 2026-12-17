from typing import Any
from urllib.parse import quote

from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun

from litellm.actions.abstract_executor import AbstractLitellmExecutor, litellm_errors
from litellm.actions.create_agent_executor import check_config_fields
from litellm.actions.utils import (
    EntityId,
    config_object,
    entity_id_or_none,
    resolve_requested_mcp_servers,
)
from litellm.core.exporters.agent.exporter import AGENTS_ENDPOINT
from litellm.helpers.exceptions import LitellmActionError

UPDATING_STATUS_LABEL = "Updating agent"
UPDATE_FAILED_STATUS_LABEL = "Update failed"
UPDATED_STATUS_LABEL = "Agent updated"


def agent_endpoint(agent_id: str) -> str:
    return f"{AGENTS_ENDPOINT}/{quote(agent_id, safe='')}"


def _set(value: str | None) -> str | None:
    """A text input's value, or None when it was left empty."""
    if value is None or not value.strip():
        return None
    return value.strip()


class UpdateAgentInputs(AbstractActionInput):
    agentId: EntityId
    name: str | None = None
    url: str | None = None
    description: str | None = None
    # Port can send null or an empty list for an optional input left empty.
    mcpServers: list[EntityId] | None = None
    config: dict[str, Any] | None = None

    @property
    def extra(self) -> dict[str, Any]:
        return self.config or {}


def _stored_object(agent: dict[str, Any], key: str) -> dict[str, Any]:
    value = agent.get(key)
    return value if isinstance(value, dict) else {}


def build_patch_body(
    inputs: UpdateAgentInputs, agent: dict[str, Any], mcp_servers: list[str] | None
) -> tuple[dict[str, Any], list[str]]:
    """Build the `PATCH /v1/agents/{agent_id}` body and name what it changes.

    The proxy replaces `agent_card_params`, `litellm_params`, and
    `object_permission.mcp_servers` as a whole, so the card and the params
    start from the stored agent and only the given keys change. Fields that
    are not given are left out of the patch and stay as they are.
    """
    body: dict[str, Any] = {
        key: value
        for key, value in inputs.extra.items()
        if key not in ("agent_card_params", "litellm_params")
    }
    changed = sorted(body)

    if "litellm_params" in inputs.extra:
        body["litellm_params"] = {
            **_stored_object(agent, "litellm_params"),
            **config_object(inputs.extra, "litellm_params"),
        }
        changed.append("litellm_params")

    name, url, description = (
        _set(inputs.name),
        _set(inputs.url),
        _set(inputs.description),
    )
    card_changes = config_object(inputs.extra, "agent_card_params")
    if name:
        body["agent_name"] = name
        card_changes = {**card_changes, "name": name}
        changed.insert(0, "name")
    if url:
        card_changes = {**card_changes, "url": url}
        changed.append("url")
    if description:
        card_changes = {**card_changes, "description": description}
        changed.append("description")
    if "agent_card_params" in inputs.extra:
        changed.append("agent_card_params")
    if card_changes:
        body["agent_card_params"] = {
            **_stored_object(agent, "agent_card_params"),
            **card_changes,
        }

    if mcp_servers is not None:
        body["object_permission"] = {"mcp_servers": mcp_servers}
        changed.append("MCP servers")
    return body, changed


def _join(items: list[str]) -> str:
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def _mcp_servers(agent: object) -> list[str]:
    permission = agent.get("object_permission") if isinstance(agent, dict) else None
    servers = permission.get("mcp_servers") if isinstance(permission, dict) else None
    if not isinstance(servers, list):
        return []
    return [server for server in servers if isinstance(server, str)]


class UpdateAgentExecutor(AbstractLitellmExecutor):
    """Update a LiteLLM agent with `PATCH /v1/agents/{agent_id}`.

    Only the inputs that are set change. The action reads the agent first
    because the proxy replaces the agent card and litellm_params as a whole:
    a new description must be sent with the rest of the stored card, or the
    card would lose its url. `mcpServers` replaces the agent's MCP servers.
    """

    ACTION_NAME = "update_agent"

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        # Each run reads the agent and writes it back, so two runs on one agent
        # go one at a time instead of overwriting each other's change. A
        # workflow can pass the agent entity, so read its identifier the same
        # way the input model does.
        return entity_id_or_none(run.execution_properties.get("agentId"))

    async def execute(self, run: IntegrationRun) -> None:
        inputs = UpdateAgentInputs.from_execution_properties(run.execution_properties)
        check_config_fields(inputs.extra)
        requested = inputs.mcpServers or []

        await ocean.port_client.post_run_log(
            run,
            f"Updating LiteLLM agent {inputs.agentId}",
            status_label=UPDATING_STATUS_LABEL,
            should_raise=False,
        )

        # Only list MCP servers when some are requested, so a key that cannot
        # read them can still update other fields.
        lookup = await self.mcp_server_lookup() if requested else None
        mcp_servers = (
            resolve_requested_mcp_servers(requested, lookup)
            if lookup is not None
            else None
        )

        endpoint = agent_endpoint(inputs.agentId)
        with litellm_errors(
            f"Could not read LiteLLM agent {inputs.agentId}",
            UPDATE_FAILED_STATUS_LABEL,
        ):
            agent = await self.client.send_api_request(endpoint)
        if not isinstance(agent, dict):
            raise LitellmActionError(
                f"LiteLLM returned agent {inputs.agentId} in an unexpected shape, "
                "so it was left unchanged.",
                status_label=UPDATE_FAILED_STATUS_LABEL,
            )

        body, changed = build_patch_body(inputs, agent, mcp_servers)
        if not body:
            raise LitellmActionError(
                "Nothing to update. Set at least one of name, url, description, "
                "mcpServers, or config.",
                status_label="Invalid inputs",
            )

        with litellm_errors(
            f"Could not update LiteLLM agent {inputs.agentId}",
            UPDATE_FAILED_STATUS_LABEL,
        ):
            updated = await self.client.send_api_request(
                endpoint, method="PATCH", json_data=body
            )
        logger.info(
            "Updated {} of LiteLLM agent {} for run {}",
            ", ".join(changed),
            inputs.agentId,
            run.id,
        )

        if isinstance(updated, dict):
            await self._register(updated, lookup, run)
        if isinstance(run, WorkflowNodeRun):
            agent_name = (
                updated.get("agent_name") if isinstance(updated, dict) else None
            )
            run.output.update(
                {
                    "agentId": inputs.agentId,
                    "agentName": agent_name if isinstance(agent_name, str) else None,
                    "mcpServers": _mcp_servers(updated),
                    "updated": changed,
                }
            )

        await ocean.port_client.report_run_completed(
            run,
            True,
            f"Updated the {_join(changed)} of LiteLLM agent {inputs.agentId}.",
            status_label=UPDATED_STATUS_LABEL,
        )

    async def _register(
        self,
        agent: dict[str, Any],
        lookup: dict[str, str] | None,
        run: IntegrationRun,
    ) -> None:
        """Upsert the updated agent into the catalog.

        The MCP relation needs the server lookup. When the run did not need it
        but the agent has servers, it is read now; a key that cannot read MCP
        servers leaves the catalog to the next resync rather than writing the
        agent without its servers.
        """
        if lookup is None and _mcp_servers(agent):
            try:
                lookup = await self.mcp_server_lookup()
            except LitellmActionError as error:
                await ocean.port_client.post_run_log(
                    run,
                    "The agent changed in LiteLLM but could not be updated in "
                    f"Port until the next resync: {error}",
                    level="WARNING",
                    should_raise=False,
                )
                return
        await self.register_agent(agent, lookup or {}, run)
