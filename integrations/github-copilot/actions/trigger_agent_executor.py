import asyncio
from dataclasses import dataclass
from typing import Any

import httpx
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun
from port_ocean.exceptions.execution_manager import ActionExecutionError

from actions.abstract_executor import AbstractCopilotExecutor, copilot_errors
from actions.exceptions import CopilotActionError
from actions.inputs import TriggerAgentInputs
from actions.task_wait import TaskOutcome, first_session, wait_for_task
from kinds import ObjectKind

LOOKUP_TIMEOUT_SECONDS = 60.0
CATALOG_TIMEOUT_SECONDS = 60.0

STARTED_LABEL = "Task started"
_START_PREFIX = "Could not start the task"
_START_FAILED_LABEL = "Start failed"
_START_HINTS = {
    403: (
        "The token needs the repository permission 'Agent tasks: Read and write', "
        "and the account a Copilot Business or Enterprise plan."
    ),
    # The repository was found before the start, so its name isn't the problem.
    404: (
        "The repository exists, so check the token's repository permission 'Agent "
        "tasks: Read and write', that Copilot cloud agent is enabled for the "
        "repository, and the custom agent and base branch if you set them."
    ),
}
_LOOKUP_HINTS = {
    403: (
        "Check that the token has access to the organization and the repository, "
        "including any approval or SSO authorization the organization requires."
    ),
}


@dataclass(frozen=True)
class _Result:
    success: bool
    message: str
    status_label: str


@dataclass
class _StartedTask:
    organization: dict[str, Any]
    repository: dict[str, Any]
    task: dict[str, Any]
    link: str
    # Set as soon as the run's result is known, so that a shutdown reports it.
    result: _Result | None = None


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
        organization, repository = await self._find_repository(inputs)
        started = await self._start_task(run, inputs, organization, repository)

        # The task is paid for from here on. Nothing below may make the run look
        # like nothing started, or the user would start and pay for it again.
        try:
            await self._follow_task(run, inputs, started)
        except asyncio.CancelledError:
            await self._report(
                run,
                started.result
                or _Result(
                    False,
                    "The integration stopped while waiting. The task is still "
                    f"running.\nTask: {started.link}",
                    "Wait interrupted",
                ),
            )
            raise
        except ActionExecutionError:
            raise
        except Exception as error:
            logger.exception(f"Failed to follow Copilot task {started.link}")
            if started.result:
                await self._report(run, started.result)
                return
            raise CopilotActionError(
                f"The task started, but following it failed: {error}\n"
                f"Task: {started.link}",
                status_label="Wait failed",
            ) from error

    async def _find_repository(
        self, inputs: TriggerAgentInputs
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        with copilot_errors(
            "Could not look up the repository", "Lookup failed", _LOOKUP_HINTS
        ):
            try:
                # The transport can wait up to an hour for GitHub's hourly
                # budget, while the run shows nothing.
                async with asyncio.timeout(LOOKUP_TIMEOUT_SECONDS):
                    organization = await self.client.get_organization()
                    name = inputs.repository_name(organization["login"])
                    repository = await self.client.get_repository(organization, name)
            except TimeoutError as error:
                raise CopilotActionError(
                    "GitHub didn't answer within "
                    f"{LOOKUP_TIMEOUT_SECONDS:.0f} seconds. No task was started.",
                    status_label="Lookup failed",
                ) from error
        if repository is None:
            raise CopilotActionError(
                f"Repository {organization['login']}/{name} was not found. The name "
                "is wrong or the token has no access to it.",
                status_label="Unknown repository",
            )
        return organization, repository

    async def _start_task(
        self,
        run: IntegrationRun,
        inputs: TriggerAgentInputs,
        organization: dict[str, Any],
        repository: dict[str, Any],
    ) -> _StartedTask:
        full_name = f"{organization['login']}/{repository['name']}"
        tasks_url = f"{repository['html_url']}/tasks"
        await self.post_log(
            run,
            f"Starting a Copilot task in {full_name}",
            status_label="Starting task",
        )
        try:
            task = await self._create_task(
                run, inputs, organization, repository, tasks_url
            )
        except asyncio.CancelledError:
            await self._report(
                run,
                _Result(
                    False,
                    "The integration stopped while starting the task. Check the "
                    "repository's tasks page before running the action again: "
                    f"{tasks_url}",
                    "Start interrupted",
                ),
            )
            raise
        link = task.get("html_url") or f"{tasks_url}/{task['id']}"
        return _StartedTask(organization, repository, task, link)

    async def _create_task(
        self,
        run: IntegrationRun,
        inputs: TriggerAgentInputs,
        organization: dict[str, Any],
        repository: dict[str, Any],
        tasks_url: str,
    ) -> dict[str, Any]:
        """Send the POST. Says so when a failure leaves it unknown if a task started."""

        def may_have_started(reason: str) -> CopilotActionError:
            return CopilotActionError(
                f"{_START_PREFIX}: {reason}. The task may have started, so check "
                f"the repository's tasks page before running the action again: "
                f"{tasks_url}",
                status_label=_START_FAILED_LABEL,
            )

        body = inputs.to_request_body()
        with copilot_errors(_START_PREFIX, _START_FAILED_LABEL, _START_HINTS):
            try:
                task = await self.retry_when_rate_limited(
                    run,
                    lambda: self.client.create_agent_task(
                        organization, repository, body
                    ),
                )
            # These never reached GitHub.
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
                raise
            except httpx.HTTPStatusError as error:
                status = error.response.status_code
                if status >= 500:
                    raise may_have_started(f"GitHub answered {status}") from error
                raise
            except httpx.RequestError as error:
                raise may_have_started(
                    f"no answer from GitHub ({type(error).__name__})"
                ) from error
            # A 2xx body that isn't JSON.
            except ValueError as error:
                raise may_have_started("GitHub's answer was unreadable") from error
        if not isinstance(task, dict) or not task.get("id"):
            raise may_have_started("GitHub's answer had no task id")
        return task

    async def _follow_task(
        self, run: IntegrationRun, inputs: TriggerAgentInputs, started: _StartedTask
    ) -> None:
        if not inputs.reportCompletion:
            started.result = _Result(
                True,
                f"Copilot started the task.\nTask: {started.link}",
                STARTED_LABEL,
            )
        start_output = self._start_output(started)
        # Set before the first await, so that every later report keeps it, also
        # when update_run_started fails.
        self._add_output(run, start_output)

        await self.post_log(
            run, f"Copilot task started: {started.link}", status_label=STARTED_LABEL
        )
        await self._mark_started(run, started, start_output)
        await self._upsert(run, started, started.task, with_sessions=False)

        if started.result:
            await self._report(run, started.result)
            return
        await self._wait_and_report(run, inputs.timeoutSeconds, started)

    def _start_output(self, started: _StartedTask) -> dict[str, Any]:
        output = {
            "taskId": started.task["id"],
            "url": started.link,
            "repository": (
                f"{started.organization['login']}/{started.repository['name']}"
            ),
            "state": started.task.get("state"),
        }
        return {key: value for key, value in output.items() if value is not None}

    def _add_output(self, run: IntegrationRun, output: dict[str, Any]) -> None:
        # Only workflow nodes have an output. Completing the run sends it.
        if isinstance(run, WorkflowNodeRun):
            run.output = {**run.output, **output}

    async def _mark_started(
        self, run: IntegrationRun, started: _StartedTask, output: dict[str, Any]
    ) -> None:
        try:
            await ocean.port_client.update_run_started(
                run,
                started.link,
                f"github_copilot:{started.task['id']}",
                extra_output=output,
            )
        except Exception as error:
            logger.warning(f"Failed to mark the run as started: {error}")

    async def _upsert(
        self,
        run: IntegrationRun,
        started: _StartedTask,
        task: dict[str, Any],
        with_sessions: bool,
    ) -> None:
        """Best-effort catalog upsert of the task, and optionally its sessions."""
        try:
            # Looking up users can wait for GitHub's hourly limit.
            async with asyncio.timeout(CATALOG_TIMEOUT_SECONDS):
                enriched = await self.client.enrich_agent_task(
                    dict(task), started.organization, started.repository
                )
                await self.register_entity(
                    ObjectKind.COPILOT_AGENT_TASK,
                    [{k: v for k, v in enriched.items() if k != "sessions"}],
                    run,
                )
                if with_sessions:
                    await self.register_entity(
                        ObjectKind.COPILOT_AGENT_SESSION,
                        await self.client.enrich_task_sessions(enriched),
                        run,
                    )
        except Exception as error:
            message = (
                "Failed to upsert the task into the catalog (continuing): "
                f"{type(error).__name__} {error}"
            )
            logger.warning(message)
            await self.post_log(run, message, level="WARNING")

    async def _wait_and_report(
        self, run: IntegrationRun, timeout: float, started: _StartedTask
    ) -> None:
        async def fetch() -> dict[str, Any] | None:
            return await self.client.get_agent_task(
                started.organization,
                started.repository,
                started.task["id"],
                skip_retry=True,
            )

        async def on_state_change(state: str) -> None:
            await self.post_log(
                run,
                f"Copilot task is {state}: {started.link}",
                status_label="Agent running",
            )

        outcome = await wait_for_task(fetch, timeout, on_state_change, started.link)
        result = await self._complete(run, started, outcome)
        if not result.success:
            raise CopilotActionError(result.message, status_label=result.status_label)
        await self._report(run, result)

    async def _complete(
        self, run: IntegrationRun, started: _StartedTask, outcome: TaskOutcome
    ) -> _Result:
        """Record the result, output and catalog entities of a task we stopped waiting for."""

        def result_with(
            pull_request_url: str | None = None, head_branch: str | None = None
        ) -> _Result:
            return _Result(
                outcome.success,
                outcome.message(started.link, pull_request_url, head_branch),
                outcome.status_label,
            )

        # Known before any lookup, so a shutdown during one reports it.
        started.result = result_with()
        task = outcome.task
        if task is None:
            return started.result

        branch = self._artifact_data(task, "branch")
        head_branch = self._branch_name(branch.get("head_ref"))
        started.result = result_with(head_branch=head_branch)
        session = first_session(task) or {}
        output = {
            "state": task.get("state"),
            "sessionId": session.get("id"),
            "model": session.get("model"),
            "headBranch": head_branch,
            "baseBranch": self._branch_name(branch.get("base_ref")),
        }
        self._add_output(run, {k: v for k, v in output.items() if v})

        if pull_request_url := await self._find_pull_request(
            started, task, head_branch
        ):
            started.result = result_with(pull_request_url, head_branch)
            self._add_output(run, {"pullRequestUrl": pull_request_url})

        await self._upsert(run, started, task, with_sessions=True)
        return started.result

    async def _find_pull_request(
        self, started: _StartedTask, task: dict[str, Any], head_branch: str | None
    ) -> str | None:
        pull_id = self._artifact_data(task, "pull").get("id")
        if not pull_id or not head_branch:
            return None
        try:
            return await self.client.find_pull_request_url(
                started.organization, started.repository, head_branch, pull_id
            )
        except Exception as error:
            logger.warning(f"Failed to look up the pull request: {error}")
            return None

    @staticmethod
    def _artifact_data(task: dict[str, Any], kind: str) -> dict[str, Any]:
        for artifact in task.get("artifacts") or []:
            if artifact.get("type") == kind:
                return artifact.get("data") or {}
        return {}

    @staticmethod
    def _branch_name(ref: str | None) -> str | None:
        return ref.removeprefix("refs/heads/") if ref else None

    async def _report(self, run: IntegrationRun, result: _Result) -> None:
        """Complete the run. A failure is only logged."""
        # Raising would make core report a started task as failed to execute, or
        # replace the CancelledError of a shutdown.
        # An ActionRun's message is posted before its status, so a failed log
        # would leave the run in progress. The second try only patches the status.
        for message in (result.message, None):
            try:
                await ocean.port_client.report_run_completed(
                    run,
                    success=result.success,
                    message=message,
                    status_label=result.status_label,
                )
                return
            except Exception as error:
                logger.warning(f"Failed to report the run's result: {error}")
