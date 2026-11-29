from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import WorkflowNodeRun
from port_ocean.exceptions.execution_manager import ActionExecutionError

from cursor_cloud_agents.actions.abstract_executor import AbstractCursorExecutor
from cursor_cloud_agents.actions.create_agent.context import CreateAgentContext
from cursor_cloud_agents.actions.create_agent.models import CreateAgentV1Response
from cursor_cloud_agents.actions.request_bodies import parse_v1_create_body
from cursor_cloud_agents.actions.utils import build_v1_create_body
from cursor_cloud_agents.clients.endpoints import V1_AGENTS
from cursor_cloud_agents.integration import ObjectKind

CREATING_STATUS_LABEL = "Creating agent"
CREATE_FAILED_STATUS_LABEL = "Creation failed"
AGENT_CREATED_STATUS_LABEL = "Agent created"


async def launch_v1_agent(
    executor: AbstractCursorExecutor, ctx: CreateAgentContext
) -> None:
    """Create a Cursor cloud agent via ``POST /v1/agents``."""
    run = ctx.run
    body = build_v1_create_body(
        prompt=ctx.prompt,
        repository=ctx.repository,
        ref=ctx.ref,
        pr_url=ctx.pr_url,
        model=ctx.model,
        auto_create_pr=ctx.auto_create_pr,
        config=ctx.config,
    )
    parse_v1_create_body(body)

    await ocean.port_client.post_run_log(
        run,
        "Creating Cursor agent",
        status_label=CREATING_STATUS_LABEL,
        should_raise=False,
    )

    try:
        response = await executor.client.send_api_request(
            "POST", V1_AGENTS, json_body=body
        )
    except Exception as error:
        raise ActionExecutionError(
            f"Failed to create Cursor agent: {error}",
            status_label=CREATE_FAILED_STATUS_LABEL,
        ) from error

    parsed = CreateAgentV1Response.model_validate(response)
    if parsed.agent is None or not parsed.agent.id:
        raise ActionExecutionError(
            "Cursor agent was created but no id was returned",
            status_label=CREATE_FAILED_STATUS_LABEL,
        )

    agent_id = parsed.agent.id
    run_id = parsed.run.id if parsed.run is not None else None

    logger.info(f"Created Cursor agent {agent_id} (v1) for run {run.id}")

    await executor.register_entity(ObjectKind.AGENT, parsed.agent.model_dump(), run)
    if parsed.run is not None and parsed.run.id:
        run_raw = {**parsed.run.model_dump(), "agentId": agent_id}
        await executor.register_entity(ObjectKind.RUN, run_raw, run)

    if isinstance(run, WorkflowNodeRun):
        run.output["agentId"] = agent_id
        run.output["runId"] = run_id
        run.output["url"] = parsed.agent.url

    await ocean.port_client.report_run_completed(
        run,
        True,
        f"Created agent {agent_id}",
        status_label=AGENT_CREATED_STATUS_LABEL,
    )
