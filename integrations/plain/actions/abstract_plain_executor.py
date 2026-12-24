from abc import abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar

from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor
from port_ocean.core.handlers.webhook.abstract_webhook_processor import (
    AbstractWebhookProcessor,
)
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun
from port_ocean.exceptions.core import OceanAbortException
from port_ocean.exceptions.execution_manager import ActionExecutionError

from actions.exceptions import PlainActionError
from plain.client import (
    MutationRetryReporter,
    PlainClient,
    mutation_retry_listener,
)
from plain.exceptions import PlainGraphQLError, PlainHTTPError, PlainMutationError


@dataclass
class ActionResult:
    message: str
    status_label: str
    output: dict[str, Any] = field(default_factory=dict)


class AbstractPlainExecutor(AbstractExecutor):
    """Shared flow for Plain actions.

    Subclasses declare ``PAYLOAD_TYPE`` and implement ``perform``; this class
    validates inputs, logs progress, maps Plain failures to run failures and
    reports completion.
    """

    WEBHOOK_PROCESSOR_CLASS: type[AbstractWebhookProcessor] | None = None
    PAYLOAD_TYPE: ClassVar[type[AbstractActionInput]]
    PROGRESS_MESSAGE: ClassVar[str]
    PROGRESS_LABEL: ClassVar[str]

    def __init__(self) -> None:
        # Actions use the optional actionsApiToken; without it the client falls
        # back to apiToken.
        self.client = PlainClient(
            api_token=ocean.integration_config.get("actions_api_token")
        )

    # Syncs, live events and actions share one Plain quota per workspace, also when
    # actions use their own API key. With the
    # centralized limiter every request already waits on the shared pool, so these
    # return False/0; otherwise a run waits only when the budget is used up.
    async def is_close_to_rate_limit(self, run: IntegrationRun) -> bool:
        return self.client.rate_limiter.is_close_to_rate_limit()

    async def get_remaining_seconds_until_rate_limit(
        self, run: IntegrationRun
    ) -> float:
        return self.client.rate_limiter.seconds_until_rate_limit_reset()

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        """Run actions on the same thread sequentially."""
        return run.execution_properties.get("threadId") or None

    @abstractmethod
    async def perform(self, payload: Any) -> ActionResult:
        """Call Plain and describe the result."""

    async def execute(self, run: IntegrationRun) -> None:
        payload = self.PAYLOAD_TYPE.from_execution_properties(run.execution_properties)
        await ocean.port_client.post_run_log(
            run,
            self.PROGRESS_MESSAGE,
            status_label=self.PROGRESS_LABEL,
            should_raise=False,
        )

        async def report_retry(wait: float, retry: int, max_retries: int) -> None:
            await ocean.port_client.post_run_log(
                run,
                f"Plain rate limited the request; retrying in {wait:.0f}s "
                f"(retry {retry} of {max_retries})",
                level="WARNING",
                # No status label: the run keeps its progress label, and a late
                # retry log can never replace the final one.
                should_raise=False,
            )

        reporter = MutationRetryReporter(report_retry)
        listener_token = mutation_retry_listener.set(reporter)
        try:
            result = await self.perform(payload)
        except ActionExecutionError:
            raise
        except (
            PlainMutationError,
            PlainGraphQLError,
            PlainHTTPError,
            # The client aborts reads that fail on a missing permission.
            OceanAbortException,
        ) as error:
            raise PlainActionError(str(error)) from error
        finally:
            # Let pending retry logs land before the run's result is reported.
            # If the run is cancelled again during the drain (shutdown), the
            # pending reports aren't cancelled; they end with the event loop.
            await reporter.drain()
            mutation_retry_listener.reset(listener_token)

        if isinstance(run, WorkflowNodeRun):
            run.output = result.output
        logger.info("Plain action completed", action=self.ACTION_NAME)
        await ocean.port_client.report_run_completed(
            run,
            success=True,
            message=result.message,
            status_label=result.status_label,
        )
