from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun
from port_ocean.exceptions.execution_manager import ActionExecutionError

from cursor_cloud_agents.actions.abstract_executor import AbstractCursorExecutor
from cursor_cloud_agents.actions.create_agent.context import CreateAgentContext
from cursor_cloud_agents.actions.create_agent.handlers import get_handler
from cursor_cloud_agents.actions.port_mcp_utils import merge_port_mcp_into_config
from cursor_cloud_agents.actions.request_bodies import parse_v1_run_body
from cursor_cloud_agents.actions.trigger_agent.models import (
    TriggerAgentInputs,
    TriggerAgentResponse,
)
from cursor_cloud_agents.actions.utils import (
    WEBHOOK_PATH,
    build_agent_link,
    build_v1_run_body,
)
from cursor_cloud_agents.clients.endpoints import v1_agent_runs
from cursor_cloud_agents.integration import ObjectKind
from cursor_cloud_agents.webhook_processors.cursor_agent_webhook_processor import (
    CursorAgentWebhookProcessor,
)

TRIGGERING_STATUS_LABEL = "Sending follow-up"
TRIGGER_FAILED_STATUS_LABEL = "Follow-up failed"
AGENT_RUNNING_STATUS_LABEL = "Agent running"
FOLLOW_UP_SENT_STATUS_LABEL = "Follow-up sent"


class TriggerAgentExecutor(AbstractCursorExecutor):
    """Executor for the `trigger_agent` action.

    Without ``agentId``, launches a new Cursor cloud agent (same inputs and
    handlers as ``create_agent``). With ``agentId``, sends a follow-up via the
    v1 Create Run API so ``config`` always applies, even when the agent was
    originally created via v0. Runs targeting the same agent are serialized via
    ``PARTITION_KEY``.

    On follow-up, when ``reportCompletion`` is set and the agent already has a
    webhook registered (v0 create with tracking), leaves the Port run
    ``IN_PROGRESS`` until ``CursorAgentWebhookProcessor`` concludes it.
    """

    ACTION_NAME = "trigger_agent"
    WEBHOOK_PROCESSOR_CLASS = CursorAgentWebhookProcessor
    WEBHOOK_PATH = WEBHOOK_PATH

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        return (run.execution_properties.get("agentId") or "").strip() or None

    async def execute(self, run: IntegrationRun) -> None:
        inputs = TriggerAgentInputs.from_execution_properties(run.execution_properties)
        agent_id = inputs.agentId.strip()
        if not agent_id:
            ctx = CreateAgentContext.from_run(run)
            await get_handler(ctx.api_version).execute(self, ctx)
            return
        await self._execute_follow_up(run, inputs, agent_id)

    async def _execute_follow_up(
        self, run: IntegrationRun, inputs: TriggerAgentInputs, agent_id: str
    ) -> None:
        report_completion = inputs.reportCompletion

        config = merge_port_mcp_into_config(
            dict(inputs.config or {}),
            run,
            enable_port_mcp=inputs.enablePortMcp,
        )
        body = build_v1_run_body(prompt=inputs.prompt, config=config)
        parse_v1_run_body(body)

        await ocean.port_client.post_run_log(
            run,
            f"Sending follow-up prompt to Cursor agent {agent_id}",
            status_label=TRIGGERING_STATUS_LABEL,
            should_raise=False,
        )

        try:
            response = await self.client.send_api_request(
                "POST", v1_agent_runs(agent_id), json_body=body
            )
        except Exception as error:
            raise ActionExecutionError(
                f"Failed to trigger Cursor agent {agent_id}: {error}",
                status_label=TRIGGER_FAILED_STATUS_LABEL,
            ) from error

        parsed_response = TriggerAgentResponse.model_validate(response)
        run_id = parsed_response.run.id if parsed_response.run is not None else None
        output = {"agentId": agent_id, "runId": run_id}

        logger.info(
            f"Triggered Cursor agent {agent_id} via run {run_id} (v1 follow-up) "
            f"for Port run {run.id}"
        )

        if run_id and parsed_response.run:
            run_raw = {**parsed_response.run.model_dump(), "agentId": agent_id}
            await self.register_entity(ObjectKind.RUN, run_raw, run)

        if isinstance(run, WorkflowNodeRun):
            run.output.update(output)

        if report_completion and await self._agent_has_registered_webhook(agent_id):
            if not run_id:
                raise ActionExecutionError(
                    f"Cursor agent {agent_id} returned no run id for follow-up",
                    status_label=TRIGGER_FAILED_STATUS_LABEL,
                )
            await ocean.port_client.update_run_started(
                run,
                build_agent_link(self.client.get_console_host(), agent_id),
                run_id,
                extra_output=output,
                status_label=AGENT_RUNNING_STATUS_LABEL,
            )
        else:
            await ocean.port_client.report_run_completed(
                run,
                True,
                f"Follow-up sent to agent {agent_id}",
                status_label=FOLLOW_UP_SENT_STATUS_LABEL,
            )

    async def _agent_has_registered_webhook(self, agent_id: str) -> bool:
        """Whether this agent was ever tracked via v0 create with a webhook.

        Cursor only registers a webhook at v0 agent launch time. The integration
        records that on the initial ``create_agent`` run by setting the Cursor
        agent id as ``externalRunId``. Best-effort: treated as untracked if the
        lookup fails.
        """
        try:
            prior_run = await ocean.port_client.find_run_by_external_id(agent_id)
        except Exception as error:
            logger.warning(
                f"Failed to look up webhook-tracked runs for Cursor agent {agent_id} "
                f"(treating as untracked): {error}"
            )
            return False
        return prior_run is not None
