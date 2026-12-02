from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import WorkflowNodeRun
from port_ocean.exceptions.execution_manager import ActionExecutionError

from cursor_cloud_agents.actions.abstract_executor import AbstractCursorExecutor
from cursor_cloud_agents.actions.create_agent.context import CreateAgentContext
from cursor_cloud_agents.actions.create_agent.handlers import CreateAgentHandler
from cursor_cloud_agents.actions.port_mcp_utils import merge_port_mcp_into_config
from cursor_cloud_agents.actions.request_bodies import parse_v1_create_body
from cursor_cloud_agents.actions.utils import build_v1_create_body
from cursor_cloud_agents.clients.endpoints import V1_AGENTS
from cursor_cloud_agents.integration import ObjectKind

CREATING_STATUS_LABEL = "Creating agent"
CREATE_FAILED_STATUS_LABEL = "Creation failed"
AGENT_CREATED_STATUS_LABEL = "Agent created"


class CreateAgentV1Handler(CreateAgentHandler):
    async def execute(
        self, executor: AbstractCursorExecutor, ctx: CreateAgentContext
    ) -> None:
        run = ctx.run
        config = merge_port_mcp_into_config(
            dict(ctx.config),
            run,
            enable_port_mcp=ctx.enable_port_mcp,
        )
        body = build_v1_create_body(
            prompt=ctx.prompt,
            repository=ctx.repository,
            ref=ctx.ref,
            pr_url=ctx.pr_url,
            model=ctx.model,
            auto_create_pr=ctx.auto_create_pr,
            config=config,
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

        agent = response.get("agent") or {}
        run_obj = response.get("run") or {}
        agent_id = agent.get("id")
        run_id = run_obj.get("id")
        if not agent_id:
            raise ActionExecutionError(
                "Cursor agent was created but no id was returned",
                status_label=CREATE_FAILED_STATUS_LABEL,
            )

        logger.info(f"Created Cursor agent {agent_id} (v1) for run {run.id}")

        await executor.register_entity(ObjectKind.AGENT, agent, run)
        if run_id:
            run_raw = dict(run_obj)
            run_raw.setdefault("agentId", agent_id)
            await executor.register_entity(ObjectKind.RUN, run_raw, run)

        if isinstance(run, WorkflowNodeRun):
            run.output["agentId"] = agent_id
            run.output["runId"] = run_id
            run.output["url"] = agent.get("url")

        await ocean.port_client.report_run_completed(
            run,
            True,
            f"Created agent {agent_id}",
            status_label=AGENT_CREATED_STATUS_LABEL,
        )
