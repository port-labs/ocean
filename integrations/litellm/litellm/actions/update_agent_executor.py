from urllib.parse import quote

from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun
from pydantic import ValidationError

from litellm.actions.abstract_executor import AbstractLitellmExecutor, litellm_errors
from litellm.actions.models import (
    AgentConfig,
    AgentConfigInput,
    AgentWriteBody,
    LiteLLMAgentDetail,
    ObjectPermission,
)
from litellm.actions.utils import (
    EntityId,
    EntityIdList,
    OptionalStr,
    entity_id_or_none,
)
from litellm.core.exporters.agent.exporter import AGENTS_ENDPOINT
from litellm.helpers.exceptions import LitellmActionError

UPDATING_STATUS_LABEL = "Updating agent"
UPDATE_FAILED_STATUS_LABEL = "Update failed"
UPDATED_STATUS_LABEL = "Agent updated"

# Merged into the stored value rather than sent as given, because the proxy
# replaces each of them as a whole.
MERGED_FIELDS = ("agent_card_params", "litellm_params")


def agent_endpoint(agent_id: str) -> str:
    return f"{AGENTS_ENDPOINT}/{quote(agent_id, safe='')}"


class UpdateAgentInputs(AbstractActionInput):
    agentId: EntityId
    name: OptionalStr = None
    url: OptionalStr = None
    description: OptionalStr = None
    # Replaces the agent's MCP servers. Empty keeps the current ones, because
    # Port sends an empty list for an optional input that was left empty.
    mcpServers: EntityIdList = []
    config: AgentConfig = AgentConfigInput()

    def changes_something(self) -> bool:
        return bool(
            self.name
            or self.url
            or self.description
            or self.mcpServers
            or self.config.fields()
        )


def build_patch_body(
    inputs: UpdateAgentInputs,
    agent: LiteLLMAgentDetail,
    mcp_servers: list[str] | None,
) -> tuple[AgentWriteBody, list[str]]:
    """Build the `PATCH /v1/agents/{agent_id}` body and name what it changes.

    The proxy replaces `agent_card_params`, `litellm_params`, and
    `object_permission.mcp_servers` as a whole, so the card and the params
    start from the stored agent and only the given keys change. Fields that
    are not given are left out of the patch and stay as they are.
    """
    config = inputs.config.fields()
    body = AgentWriteBody(
        **{key: value for key, value in config.items() if key not in MERGED_FIELDS}
    )
    changed = sorted(body.model_fields_set)

    if "litellm_params" in config:
        body.litellm_params = {
            **agent.litellm_params,
            **(inputs.config.litellm_params or {}),
        }
        changed.append("litellm_params")

    card_changes = dict(inputs.config.agent_card_params or {})
    if inputs.name:
        body.agent_name = card_changes["name"] = inputs.name
        changed.insert(0, "name")
    if inputs.url:
        card_changes["url"] = inputs.url
        changed.append("url")
    if inputs.description:
        card_changes["description"] = inputs.description
        changed.append("description")
    if "agent_card_params" in config:
        changed.append("agent_card_params")
    if card_changes or "agent_card_params" in config:
        body.agent_card_params = {**agent.agent_card_params, **card_changes}

    if mcp_servers is not None:
        body.object_permission = ObjectPermission(mcp_servers=mcp_servers)
        changed.append("MCP servers")
    return body, changed


def _join(items: list[str]) -> str:
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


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
        # go one at a time instead of overwriting each other's change.
        return entity_id_or_none(run.execution_properties.get("agentId"))

    async def execute(self, run: IntegrationRun) -> None:
        inputs = UpdateAgentInputs.from_execution_properties(run.execution_properties)
        if not inputs.changes_something():
            raise LitellmActionError(
                "Nothing to update. Set at least one of name, url, description, "
                "mcpServers, or config.",
                status_label="Invalid inputs",
            )

        await ocean.port_client.post_run_log(
            run,
            f"Updating LiteLLM agent {inputs.agentId}",
            status_label=UPDATING_STATUS_LABEL,
            should_raise=False,
        )
        mcp_servers, mcp_lookup = await self.resolve_mcp_servers(inputs.mcpServers)

        endpoint = agent_endpoint(inputs.agentId)
        with litellm_errors(
            f"Could not read LiteLLM agent {inputs.agentId}",
            UPDATE_FAILED_STATUS_LABEL,
        ):
            stored = await self.client.send_api_request(endpoint)
        try:
            agent = LiteLLMAgentDetail.model_validate(stored)
        except ValidationError:
            raise LitellmActionError(
                f"LiteLLM returned agent {inputs.agentId} in an unexpected shape, "
                "so it was left unchanged.",
                status_label=UPDATE_FAILED_STATUS_LABEL,
            )

        body, changed = build_patch_body(inputs, agent, mcp_servers)

        with litellm_errors(
            f"Could not update LiteLLM agent {inputs.agentId}",
            UPDATE_FAILED_STATUS_LABEL,
        ):
            raw = await self.client.send_api_request(
                endpoint, method="PATCH", json_data=body.payload()
            )
        logger.info(
            "Updated {} of LiteLLM agent {} for run {}",
            ", ".join(changed),
            inputs.agentId,
            run.id,
        )

        # The change is made, so a reply in another shape only skips the
        # catalog update and the output's details.
        updated = _agent_or_none(raw)
        if updated is not None:
            await self.register_agent(updated, run, mcp_lookup)
        if isinstance(run, WorkflowNodeRun):
            run.output.update(
                {
                    "agentId": inputs.agentId,
                    "agentName": updated.agent_name if updated else None,
                    "mcpServers": updated.mcp_servers if updated else [],
                    "updated": changed,
                }
            )

        await ocean.port_client.report_run_completed(
            run,
            True,
            f"Updated the {_join(changed)} of LiteLLM agent {inputs.agentId}.",
            status_label=UPDATED_STATUS_LABEL,
        )


def _agent_or_none(raw: object) -> LiteLLMAgentDetail | None:
    try:
        return LiteLLMAgentDetail.model_validate(raw)
    except ValidationError:
        return None
