from abc import abstractmethod
from typing import Any, ClassVar

from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor
from port_ocean.core.handlers.webhook.abstract_webhook_processor import (
    AbstractWebhookProcessor,
)
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun

from gcp_core.actions.agent_runtime import seconds_until_quota
from gcp_core.actions.exceptions import AgentRuntimeError, AgentTaskFailedError
from gcp_core.actions.models import (
    MAX_REPLY_IN_LOG,
    MAX_REPLY_IN_MESSAGE,
    MAX_REPLY_IN_OUTPUT,
    RESOURCE_NAME_PATTERN,
    WAITING_TASK_STATES,
    AgentReply,
    cap,
)

REPLIED_STATUS_LABEL = "Agent replied"
INPUT_REQUIRED_STATUS_LABEL = "Input required"
TASK_RUNNING_STATUS_LABEL = "Task running"


class AbstractGCPExecutor(AbstractExecutor):
    """Base executor for GCP actions, so each action only implements `_execute`."""

    WEBHOOK_PROCESSOR_CLASS: type[AbstractWebhookProcessor] | None = None

    FAILED_STATUS_LABEL: ClassVar[str]
    QUOTAS: ClassVar[tuple[str, ...]] = ()

    async def execute(self, run: IntegrationRun) -> None:
        """Run the action, labelling a refusal by Google with the step that failed."""
        try:
            await self._execute(run)
        except AgentRuntimeError as error:
            error.status_label = self.FAILED_STATUS_LABEL
            raise

    @abstractmethod
    async def _execute(self, run: IntegrationRun) -> None: ...

    async def is_close_to_rate_limit(self, run: IntegrationRun) -> bool:
        return await self.get_remaining_seconds_until_rate_limit(run) > 0

    async def get_remaining_seconds_until_rate_limit(
        self, run: IntegrationRun
    ) -> float:
        name = run.execution_properties.get("agentRuntime")
        if not isinstance(name, str) or not RESOURCE_NAME_PATTERN.fullmatch(name):
            return 0.0
        return await seconds_until_quota(name, self.QUOTAS)

    async def _log(
        self, run: IntegrationRun, message: str, status_label: str | None = None
    ) -> None:
        await ocean.port_client.post_run_log(
            run, message, status_label=status_label, should_raise=False
        )

    def _publish(self, run: IntegrationRun, output: dict[str, Any]) -> None:
        """Publish the output early, because Ocean keeps it when the run fails."""
        if isinstance(run, WorkflowNodeRun):
            run.output = output

    async def _report_reply(
        self,
        run: IntegrationRun,
        reply: AgentReply,
        output: dict[str, Any],
        unfinished: str,
    ) -> None:
        """Complete the run from what the agent answered, or fail it if the agent failed."""
        name = output["agentRuntime"]
        output = output | {
            key: value
            for key, value in (
                ("state", reply.state),
                ("contextId", reply.contextId),
                ("taskId", reply.taskId),
                ("answer", cap(reply.text, MAX_REPLY_IN_OUTPUT)),
            )
            if value
        }
        self._publish(run, output)
        if reply.text:
            await self._log(run, f"Agent reply:\n{cap(reply.text, MAX_REPLY_IN_LOG)}")

        if reply.error:
            ids = ", ".join(
                f"{key}: {output[key]}"
                for key in ("sessionId", "contextId", "taskId")
                if key in output
            )
            raise AgentTaskFailedError(
                f"Agent runtime '{name}' {cap(reply.error, MAX_REPLY_IN_MESSAGE)}"
                + (f" ({ids})" if ids else "")
            )

        said = cap(reply.text, MAX_REPLY_IN_MESSAGE)
        if reply.state in WAITING_TASK_STATES:
            message = (
                f"Agent runtime {name} needs an answer to continue ({reply.state}): {said}\n"
                f"Run trigger_agent again with this contextId and taskId to answer it."
            )
            status_label = INPUT_REQUIRED_STATUS_LABEL
        elif not reply.ended:
            message = f"Task {reply.taskId} on agent runtime {name} is {reply.state}. {unfinished}"
            status_label = TASK_RUNNING_STATUS_LABEL
        else:
            message = (
                f"Agent runtime {name} replied: {said or '(no text in the reply)'}"
            )
            status_label = REPLIED_STATUS_LABEL
        await self._complete(
            run, message=message, status_label=status_label, output=output
        )

    async def _complete(
        self,
        run: IntegrationRun,
        *,
        message: str,
        status_label: str,
        output: dict[str, Any],
    ) -> None:
        self._publish(run, output)
        if not isinstance(run, WorkflowNodeRun):
            carried = ", ".join(
                f"{key}: {value}"
                for key, value in output.items()
                if isinstance(value, str | int | bool) and key != "answer"
            )
            if carried:
                message = f"{message} ({carried})"

        await ocean.port_client.report_run_completed(
            run,
            success=True,
            message=message,
            status_label=status_label,
        )
