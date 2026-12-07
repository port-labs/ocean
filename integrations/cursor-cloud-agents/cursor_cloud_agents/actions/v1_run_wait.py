from __future__ import annotations

import asyncio

from loguru import logger
from pydantic import ValidationError
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun
from port_ocean.exceptions.execution_manager import ActionExecutionError

from cursor_cloud_agents.actions.abstract_executor import AbstractCursorExecutor
from cursor_cloud_agents.actions.cursor_models import V1AgentRun
from cursor_cloud_agents.actions.utils import build_agent_link
from cursor_cloud_agents.clients.endpoints import v1_agent_run
from cursor_cloud_agents.integration import ObjectKind

_TERMINAL_STATUS_LABELS = {
    "FINISHED": "Agent finished",
    "ERROR": "Agent errored",
    "CANCELLED": "Agent cancelled",
    "EXPIRED": "Agent expired",
}

POLL_INTERVAL_SECONDS = 5.0
MAX_POLL_ATTEMPTS = 120  # 10 minutes at the default interval

AGENT_RUNNING_STATUS_LABEL = "Agent running"
AGENT_WAIT_TIMED_OUT_STATUS_LABEL = "Timed out"
RUN_WAIT_FAILED_STATUS_LABEL = "Run wait failed"


async def _poll_v1_run(
    executor: AbstractCursorExecutor, agent_id: str, run_id: str
) -> V1AgentRun:
    for attempt in range(1, MAX_POLL_ATTEMPTS + 1):
        try:
            run_raw = await executor.client.send_api_request(
                "GET", v1_agent_run(agent_id, run_id)
            )
        except Exception as error:
            logger.warning(
                f"Failed to poll Cursor run {run_id} for agent {agent_id} "
                f"(attempt {attempt}): {error}"
            )
            run_raw = None

        if isinstance(run_raw, dict):
            try:
                run = V1AgentRun.model_validate(run_raw)
            except ValidationError as error:
                logger.warning(
                    f"Invalid Cursor run {run_id} poll response for agent "
                    f"{agent_id} (attempt {attempt}): {error}"
                )
            else:
                if run.status_is_terminal():
                    logger.info(
                        f"Cursor run {run_id} for agent {agent_id} reached terminal "
                        f"status {run.status!r} after {attempt} poll(s)"
                    )
                    return run

        if attempt < MAX_POLL_ATTEMPTS:
            await asyncio.sleep(POLL_INTERVAL_SECONDS)

    raise ActionExecutionError(
        (
            f"Timed out waiting for Cursor run {run_id} on agent {agent_id} "
            f"after {int(MAX_POLL_ATTEMPTS * POLL_INTERVAL_SECONDS)}s"
        ),
        status_label=AGENT_WAIT_TIMED_OUT_STATUS_LABEL,
    )


async def wait_for_v1_run_and_complete_port_run(
    executor: AbstractCursorExecutor,
    run: IntegrationRun,
    *,
    agent_id: str,
    run_id: str,
    console_link: str | None = None,
) -> None:
    """Poll a v1 run until terminal, refresh catalog entities, and close the Port run."""
    await ocean.port_client.post_run_log(
        run,
        f"Waiting for Cursor run {run_id} on agent {agent_id} to complete",
        status_label=AGENT_RUNNING_STATUS_LABEL,
        should_raise=False,
    )

    try:
        cursor_run = await _poll_v1_run(executor, agent_id, run_id)
    except ActionExecutionError:
        raise
    except Exception as error:
        raise ActionExecutionError(
            f"Failed while waiting for Cursor run {run_id} on agent {agent_id}: {error}",
            status_label=RUN_WAIT_FAILED_STATUS_LABEL,
        ) from error

    status = cursor_run.reported_status()

    catalog_run = {
        **cursor_run.model_dump(exclude_defaults=True),
        "agentId": agent_id,
    }
    await executor.register_entity(ObjectKind.RUN, catalog_run, run)

    try:
        agent_raw = await executor.client.send_api_request(
            "GET", f"/v1/agents/{agent_id}"
        )
        if isinstance(agent_raw, dict):
            await executor.register_entity(ObjectKind.AGENT, agent_raw, run)
    except Exception as error:
        logger.warning(
            f"Failed to refresh Cursor agent {agent_id} after run {run_id} "
            f"completed (continuing): {error}"
        )

    if isinstance(run, WorkflowNodeRun):
        run.output.update(
            {
                "agentId": agent_id,
                "runId": run_id,
                "status": status,
                "url": console_link
                or build_agent_link(executor.client.get_console_host(), agent_id),
                **cursor_run.port_output_extras(),
            }
        )

    success = status == "FINISHED"
    await ocean.port_client.report_run_completed(
        run,
        success,
        cursor_run.completion_message(agent_id, run_id),
        status_label=_TERMINAL_STATUS_LABELS.get(status, f"Agent {status}"),
    )
