import asyncio
from typing import NamedTuple

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun

from actions.abstract_executor import CopilotActionError
from clients.github_client import GitHubClient
from clients.models import AgentTask
from clients.retry_transport import GitHubRetryTransport

POLL_INTERVAL_SECONDS = 30.0
MAX_POLL_ATTEMPTS = 21  # 10 minutes: one at once, then one per interval


class TaskResult(NamedTuple):
    success: bool
    status_label: str
    message: str


# Task and session state -> result
_FINAL_STATES = {
    "completed": TaskResult(True, "Task completed", "Copilot finished the task."),
    "waiting_for_user": TaskResult(
        True, "Awaiting input", "Copilot is waiting for input. Answer it in the task."
    ),
    "failed": TaskResult(False, "Task failed", "The task failed."),
    "timed_out": TaskResult(False, "Task expired", "The task expired."),
    "cancelled": TaskResult(False, "Task cancelled", "The task was cancelled."),
}
_ACTIVE_SESSION_STATES = ("queued", "in_progress")


def get_final_result(task: AgentTask) -> TaskResult | None:
    """The task's result, or None while it is still running."""
    session = task.latest_session
    if task.state != "idle":
        result = _FINAL_STATES.get(str(task.state))
    # A task can be idle for a moment before its session starts.
    elif session is None or any(
        s.state in _ACTIVE_SESSION_STATES for s in task.sessions or []
    ):
        result = None
    else:
        result = _FINAL_STATES.get(str(session.state), _FINAL_STATES["completed"])

    if result and not result.success and session and session.error_message:
        return result._replace(message=session.error_message)
    return result


async def wait_for_task(
    client: GitHubClient,
    run: IntegrationRun,
    owner: str,
    repo: str,
    task_id: str,
    link: str,
) -> tuple[AgentTask, TaskResult]:
    """Poll the task until it ends. Raises when it doesn't in time, or access is lost."""
    state: str | None = None
    for attempt in range(1, MAX_POLL_ATTEMPTS + 1):
        try:
            task = await client.get_agent_task(owner, repo, task_id, skip_retry=True)
        except (httpx.HTTPError, ValueError) as error:
            if (
                isinstance(error, httpx.HTTPStatusError)
                and error.response.status_code in (401, 403)
                and not GitHubRetryTransport.is_rate_limit_response(error.response)
            ):
                raise CopilotActionError(
                    f"GitHub refused access ({error.response.status_code}) while "
                    f"waiting. The task may still be running.\nTask: {link}",
                    status_label="Access lost",
                ) from error
            logger.warning(f"Failed to poll {link} (attempt {attempt}): {error!r}")
            task = None

        if task:
            if result := get_final_result(task):
                return task, result
            if task.state != state:
                state = task.state
                await ocean.port_client.post_run_log(
                    run,
                    f"Copilot task is {state}: {link}",
                    status_label="Agent running",
                )

        if attempt < MAX_POLL_ATTEMPTS:
            await asyncio.sleep(POLL_INTERVAL_SECONDS)

    raise CopilotActionError(
        f"The task didn't end within 10 minutes. It may still be running.\nTask: {link}",
        status_label="Timed out",
    )
