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
from litellm.actions.utils import EntityIdList, NonEmptyStr, OptionalStr
from litellm.core.exporters.agent.exporter import AGENTS_ENDPOINT
from litellm.helpers.exceptions import LitellmActionError

CREATING_STATUS_LABEL = "Creating agent"
CREATE_FAILED_STATUS_LABEL = "Creation failed"
CREATED_STATUS_LABEL = "Agent created"


class CreateAgentInputs(AbstractActionInput):
    name: NonEmptyStr
    url: OptionalStr = None
    description: OptionalStr = None
    mcpServers: EntityIdList = []
    config: AgentConfig = AgentConfigInput()


def build_agent_body(
    inputs: CreateAgentInputs, mcp_servers: list[str] | None
) -> AgentWriteBody:
    """Build the `POST /v1/agents` body (AgentConfig on 1.113.1).

    `config` carries AgentConfig fields such as litellm_params or
    execution_mode. The named inputs win over the same keys in the card. The
    proxy fills in the rest of the agent card (version, protocol, input modes).
    """
    card = {**(inputs.config.agent_card_params or {}), "name": inputs.name}
    if inputs.url:
        card["url"] = inputs.url
    if inputs.description:
        card["description"] = inputs.description
    body = AgentWriteBody(
        **{
            **inputs.config.fields(),
            "agent_name": inputs.name,
            "agent_card_params": card,
        }
    )
    if mcp_servers is not None:
        body.object_permission = ObjectPermission(mcp_servers=mcp_servers)
    return body


class CreateAgentExecutor(AbstractLitellmExecutor):
    """Create a LiteLLM agent with `POST /v1/agents` and finish the run.

    A LiteLLM agent points at an agent server (the card `url`) that answers
    A2A requests; LiteLLM stores the agent and fronts that server.
    """

    ACTION_NAME = "create_agent"

    async def execute(self, run: IntegrationRun) -> None:
        inputs = CreateAgentInputs.from_execution_properties(run.execution_properties)

        await ocean.port_client.post_run_log(
            run,
            f"Creating LiteLLM agent '{inputs.name}'",
            status_label=CREATING_STATUS_LABEL,
            should_raise=False,
        )
        mcp_servers, mcp_lookup = await self.check_mcp_servers(inputs.mcpServers)

        with litellm_errors(
            f"Could not create LiteLLM agent '{inputs.name}'",
            CREATE_FAILED_STATUS_LABEL,
        ):
            raw = await self.client.send_api_request(
                AGENTS_ENDPOINT,
                method="POST",
                json_data=build_agent_body(inputs, mcp_servers).fields(),
            )
        try:
            agent = LiteLLMAgentDetail.model_validate(raw)
        except ValidationError:
            raise LitellmActionError(
                f"LiteLLM did not return an agent_id after creating '{inputs.name}'. "
                "Check the agents list in LiteLLM before retrying, so the agent "
                "is not created twice.",
                status_label=CREATE_FAILED_STATUS_LABEL,
            )
        logger.info("Created LiteLLM agent {} for run {}", agent.agent_id, run.id)

        await self.register_agent(agent, run, mcp_lookup)

        if isinstance(run, WorkflowNodeRun):
            # Lets a later workflow node, such as trigger_agent, use the new agent.
            run.output.update(
                {
                    "agentId": agent.agent_id,
                    "agentName": agent.agent_name or inputs.name,
                }
            )

        await ocean.port_client.report_run_completed(
            run,
            True,
            f"Created LiteLLM agent '{inputs.name}' with id {agent.agent_id}",
            status_label=CREATED_STATUS_LABEL,
        )
