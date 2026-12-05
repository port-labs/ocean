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
from plain.client import PlainClient
from plain.constants import (
    RATE_LIMIT_RESERVE_FRACTION_FOR_ACTIONS,
    RATE_LIMIT_RESUME_FRACTION_FOR_ACTIONS,
)
from plain.rate_limit import is_close_to_rate_limit, seconds_until_quota_recovers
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
        self.client = PlainClient()

    # Plain sends x-ratelimit-* headers on every response; syncs and actions share
    # one quota, so a run waits for the quota to recover when it is nearly used up.
    async def is_close_to_rate_limit(self, run: IntegrationRun) -> bool:
        return is_close_to_rate_limit(RATE_LIMIT_RESERVE_FRACTION_FOR_ACTIONS)

    async def get_remaining_seconds_until_rate_limit(
        self, run: IntegrationRun
    ) -> float:
        return seconds_until_quota_recovers(
            RATE_LIMIT_RESERVE_FRACTION_FOR_ACTIONS,
            RATE_LIMIT_RESUME_FRACTION_FOR_ACTIONS,
        )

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

        if isinstance(run, WorkflowNodeRun):
            run.output = result.output
        logger.info("Plain action completed", action=self.ACTION_NAME)
        await ocean.port_client.report_run_completed(
            run,
            success=True,
            message=result.message,
            status_label=result.status_label,
        )
