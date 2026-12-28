from typing import Any

import httpx
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun
from port_ocean.exceptions.execution_manager import ActionExecutionError

from actions.abstract_executor import AbstractCopilotExecutor, CopilotActionError
from actions.inputs import TriggerAgentInputs
from actions.task_wait import wait_for_task
from clients.models import AgentTask

START_FAILED_LABEL = "Start failed"
STARTED_LABEL = "Task started"


class TriggerAgentExecutor(AbstractCopilotExecutor):
    """Starts a Copilot cloud agent task, and optionally waits for its result."""

    ACTION_NAME = "trigger_agent"
    ACTION_INPUTS = TriggerAgentInputs
    ACTION_ICON = "GithubCopilot"
    ACTION_DESCRIPTION = (
        "Start a GitHub Copilot cloud agent task in a repository, "
        "and optionally wait for its result"
    )

    async def execute(self, run: IntegrationRun) -> None:
        inputs = TriggerAgentInputs.from_execution_properties(run.execution_properties)
        owner, repo = inputs.owner_and_name(self.client.organization)
        tasks_url = f"{self.client.web_url}/{owner}/{repo}/tasks"

        await ocean.port_client.post_run_log(
            run,
            f"Starting a Copilot task in {owner}/{repo}",
            status_label="Starting task",
        )
        task = await self._start_task(owner, repo, inputs.to_request_body(), tasks_url)
        link = task.html_url or f"{tasks_url}/{task.id}"

        # The task is paid for from here on, so every error must link to it.
        try:
            await self._report_started(run, owner, repo, task, link)
            if inputs.reportCompletion:
                await self._wait_and_report(run, owner, repo, task.id, link)
            else:
                await ocean.port_client.report_run_completed(
                    run,
                    True,
                    f"Copilot started the task.\nTask: {link}",
                    status_label=STARTED_LABEL,
                )
        except ActionExecutionError:
            raise
        except Exception as error:
            raise CopilotActionError(
                f"The task started, but following it failed: {error!r}\nTask: {link}",
                status_label="Tracking failed",
            ) from error

    async def _start_task(
        self, owner: str, repo: str, body: dict[str, Any], tasks_url: str
    ) -> AgentTask:
        prefix = "Could not start the task"
        try:
            return await self.client.create_agent_task(owner, repo, body)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as error:
            raise CopilotActionError.from_http_error(
                error, prefix, START_FAILED_LABEL
            ) from error
        except (httpx.HTTPError, ValueError) as error:
            if (
                isinstance(error, httpx.HTTPStatusError)
                and error.response.status_code < 500
            ):
                raise CopilotActionError.from_http_error(
                    error, prefix, START_FAILED_LABEL
                ) from error
            # A timeout, a 5xx or an unreadable answer.
            raise CopilotActionError(
                f"{prefix}: {error!r}. The task may have started, so check the "
                f"repository's tasks page before running the action again: {tasks_url}",
                status_label=START_FAILED_LABEL,
            ) from error

    async def _report_started(
        self, run: IntegrationRun, owner: str, repo: str, task: AgentTask, link: str
    ) -> None:
        await ocean.port_client.post_run_log(run, f"Copilot task started: {link}")
        output = {"taskId": task.id, "url": link, "repository": f"{owner}/{repo}"}
        if task.state:
            output["state"] = task.state
        await ocean.port_client.update_run_started(
            run,
            link,
            f"github_copilot:{task.id}",
            extra_output=output,
            status_label=STARTED_LABEL,
        )
        await self.upsert_task(run, owner, repo, task)

    async def _wait_and_report(
        self, run: IntegrationRun, owner: str, repo: str, task_id: str, link: str
    ) -> None:
        task, result = await wait_for_task(self.client, run, owner, repo, task_id, link)
        await self.upsert_task(run, owner, repo, task)

        pull_request_url = None
        if task.pull_request_id and task.head_branch:
            pull_request_url = await self.client.find_pull_request_url(
                owner, repo, task.head_branch, task.pull_request_id
            )

        if isinstance(run, WorkflowNodeRun):
            session = task.first_session
            output = {
                "state": task.state,
                "sessionId": session.id if session else None,
                "model": session.model if session else None,
                "headBranch": task.head_branch,
                "baseBranch": task.base_branch,
                "pullRequestUrl": pull_request_url,
            }
            run.output.update({key: value for key, value in output.items() if value})

        lines = [result.message]
        if pull_request_url:
            lines.append(f"Pull request: {pull_request_url}")
        elif task.head_branch:
            lines.append(f"Any changes are on branch {task.head_branch}")
        lines.append(f"Task: {link}")
        await ocean.port_client.report_run_completed(
            run, result.success, "\n".join(lines), status_label=result.status_label
        )
