from __future__ import annotations

from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun
from port_ocean.exceptions.execution_manager import ActionExecutionError

from cursor_cloud_agents.actions.abstract_executor import AbstractCursorExecutor
from cursor_cloud_agents.actions.cancel_agent.models import (
    CancelAgentInputs,
    CancelRunResponse,
    GetAgentResponse,
    StopAgentResponse,
)
from cursor_cloud_agents.actions.utils import build_agent_link
from cursor_cloud_agents.integration import ObjectKind

CANCELLING_STATUS_LABEL = "Cancelling agent"
CANCEL_FAILED_STATUS_LABEL = "Cancel failed"
AGENT_CANCELLED_STATUS_LABEL = "Agent cancelled"
RUN_NOT_CANCELLABLE_STATUS_LABEL = "Cannot cancel"


class CancelAgentExecutor(AbstractCursorExecutor):
    """Executor for the ``cancel_agent`` action.

    On apiVersion v1 (default), cancels the active run via
    ``POST /v1/agents/{id}/runs/{runId}/cancel``. When ``runId`` is omitted,
    resolves ``latestRunId`` from Get Agent.

    On apiVersion v0, stops a running legacy agent via
    ``POST /v0/agents/{id}/stop``.

    Runs targeting the same agent are serialized via the partition key.
    """

    ACTION_NAME = "cancel_agent"

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        return (run.execution_properties.get("agentId") or "").strip() or None

    async def execute(self, run: IntegrationRun) -> None:
        inputs = CancelAgentInputs.from_execution_properties(run.execution_properties)
        agent_id = inputs.agentId.strip()

        await ocean.port_client.post_run_log(
            run,
            f"Cancelling Cursor agent {agent_id}",
            status_label=CANCELLING_STATUS_LABEL,
            should_raise=False,
        )

        if inputs.apiVersion == "v0":
            await self._cancel_v0(run, agent_id)
        else:
            await self._cancel_v1(run, inputs, agent_id)

    async def _cancel_v1(
        self, run: IntegrationRun, inputs: CancelAgentInputs, agent_id: str
    ) -> None:
        run_id = (inputs.runId or "").strip() or None
        if not run_id:
            run_id = await self._resolve_latest_run_id(agent_id)

        try:
            response = await self.client.send_api_request(
                "POST",
                f"/v1/agents/{agent_id}/runs/{run_id}/cancel",
                json_body={},
            )
        except Exception as error:
            raise ActionExecutionError(
                f"Failed to cancel run {run_id} for Cursor agent {agent_id}: {error}",
                status_label=CANCEL_FAILED_STATUS_LABEL,
            ) from error

        parsed = CancelRunResponse.model_validate(response)
        await self._complete_cancel(run, agent_id, run_id=parsed.id or run_id)

    async def _cancel_v0(self, run: IntegrationRun, agent_id: str) -> None:
        try:
            response = await self.client.send_api_request(
                "POST",
                f"/v0/agents/{agent_id}/stop",
                json_body={},
            )
        except Exception as error:
            raise ActionExecutionError(
                f"Failed to stop Cursor agent {agent_id}: {error}",
                status_label=CANCEL_FAILED_STATUS_LABEL,
            ) from error

        StopAgentResponse.model_validate(response)
        await self._complete_cancel(run, agent_id, run_id=None)

    async def _resolve_latest_run_id(self, agent_id: str) -> str:
        try:
            agent_payload = await self.client.send_api_request(
                "GET", f"/v1/agents/{agent_id}"
            )
        except Exception as error:
            raise ActionExecutionError(
                f"Could not read Cursor agent {agent_id} to resolve latestRunId: {error}",
                status_label=CANCEL_FAILED_STATUS_LABEL,
            ) from error

        agent = GetAgentResponse.model_validate(agent_payload)
        latest_run_id = (agent.latestRunId or "").strip()
        if not latest_run_id:
            raise ActionExecutionError(
                f"Cursor agent {agent_id} has no latestRunId to cancel",
                status_label=RUN_NOT_CANCELLABLE_STATUS_LABEL,
            )
        return latest_run_id

    async def _complete_cancel(
        self,
        run: IntegrationRun,
        agent_id: str,
        *,
        run_id: str | None,
    ) -> None:
        logger.info(
            f"Cancelled Cursor agent {agent_id}"
            + (f" run {run_id}" if run_id else "")
            + f" for Port run {run.id}"
        )

        try:
            agent_raw = await self.client.send_api_request(
                "GET", f"/v1/agents/{agent_id}"
            )
            agent = GetAgentResponse.model_validate(agent_raw)
            await self.register_entity(ObjectKind.AGENT, agent.model_dump(), run)
        except Exception as error:
            logger.warning(
                f"Failed to refresh Cursor agent {agent_id} in the catalog "
                f"after cancel (continuing): {error}"
            )

        if run_id:
            try:
                run_raw = await self.client.send_api_request(
                    "GET", f"/v1/agents/{agent_id}/runs/{run_id}"
                )
                if isinstance(run_raw, dict):
                    run_raw = {**run_raw, "agentId": agent_id}
                    await self.register_entity(ObjectKind.RUN, run_raw, run)
            except Exception as error:
                logger.warning(
                    f"Failed to refresh Cursor run {run_id} for agent {agent_id} "
                    f"in the catalog after cancel (continuing): {error}"
                )

        output = {
            "agentId": agent_id,
            "agentUrl": build_agent_link(self.client.get_console_host(), agent_id),
        }
        if run_id:
            output["runId"] = run_id

        if isinstance(run, WorkflowNodeRun):
            run.output.update(output)

        await ocean.port_client.report_run_completed(
            run,
            True,
            f"Cancelled agent {agent_id}" + (f" (run {run_id})" if run_id else ""),
            status_label=AGENT_CANCELLED_STATUS_LABEL,
        )
