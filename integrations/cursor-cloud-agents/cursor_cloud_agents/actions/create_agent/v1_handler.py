from loguru import logger
from pydantic import ValidationError
from port_ocean.context.ocean import ocean
from port_ocean.core.models import WorkflowNodeRun
from port_ocean.exceptions.execution_manager import ActionExecutionError

from cursor_cloud_agents.actions.abstract_executor import AbstractCursorExecutor
from cursor_cloud_agents.actions.create_agent.context import CreateAgentContext
from cursor_cloud_agents.actions.create_agent.handlers import CreateAgentHandler
from cursor_cloud_agents.actions.cursor_models import CreateAgentV1Response
from cursor_cloud_agents.actions.request_bodies import parse_v1_create_body
from cursor_cloud_agents.actions.utils import (
    build_agent_link,
    build_v1_create_body,
    merge_port_mcp_into_config,
)
from cursor_cloud_agents.actions.v1_run_wait import (
    AGENT_RUNNING_STATUS_LABEL,
    wait_for_v1_run_and_complete_port_run,
)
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

        try:
            parsed = CreateAgentV1Response.model_validate(response)
        except ValidationError as error:
            raise ActionExecutionError(
                f"Cursor agent was created but the response was invalid: {error}",
                status_label=CREATE_FAILED_STATUS_LABEL,
            ) from error

        agent_id = parsed.agent.id
        run_id = parsed.run.id if parsed.run is not None else None

        logger.info(f"Created Cursor agent {agent_id} (v1) for run {run.id}")

        await executor.register_entity(
            ObjectKind.AGENT,
            parsed.agent.model_dump(exclude_defaults=True),
            run,
        )
        if run_id and parsed.run is not None:
            await executor.register_entity(
                ObjectKind.RUN,
                {**parsed.run.model_dump(exclude_defaults=True), "agentId": agent_id},
                run,
            )

        agent_url = parsed.agent.url or build_agent_link(
            executor.client.get_console_host(), agent_id
        )
        output: dict[str, object] = {
            "agentId": agent_id,
            "runId": run_id,
            "url": agent_url,
        }
        if isinstance(run, WorkflowNodeRun):
            run.output.update(output)

        if ctx.report_completion:
            if not run_id:
                raise ActionExecutionError(
                    f"Cursor agent {agent_id} returned no run id for v1 wait",
                    status_label=CREATE_FAILED_STATUS_LABEL,
                )
            await ocean.port_client.update_run_started(
                run,
                agent_url,
                run_id,
                extra_output=output,
                status_label=AGENT_RUNNING_STATUS_LABEL,
            )
            await wait_for_v1_run_and_complete_port_run(
                executor,
                run,
                agent_id=agent_id,
                run_id=run_id,
                console_link=agent_url,
            )
            return

        await ocean.port_client.report_run_completed(
            run,
            True,
            f"Created agent {agent_id}",
            status_label=AGENT_CREATED_STATUS_LABEL,
        )
