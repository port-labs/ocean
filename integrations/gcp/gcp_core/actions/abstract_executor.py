from typing import Any

from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor
from port_ocean.core.handlers.webhook.abstract_webhook_processor import (
    AbstractWebhookProcessor,
)
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun


class AbstractGCPExecutor(AbstractExecutor):
    """Base executor for GCP actions, so each action only implements `execute`.

    The credential is the integration's own and there is no client to hold here.
    """

    WEBHOOK_PROCESSOR_CLASS: type[AbstractWebhookProcessor] | None = None

    async def is_close_to_rate_limit(self, run: IntegrationRun) -> bool:
        return False

    async def get_remaining_seconds_until_rate_limit(
        self, run: IntegrationRun
    ) -> float:
        return 0.0

    async def _complete(
        self,
        run: IntegrationRun,
        *,
        message: str,
        status_label: str,
        output: dict[str, Any],
    ) -> None:
        if isinstance(run, WorkflowNodeRun):
            run.output = output
        else:
            # An action run has no `output`, so anything a caller needs in order to continue,
            # poll or cancel this work reaches them here or not at all.
            carried = ", ".join(
                f"{key}: {value}"
                for key, value in output.items()
                if isinstance(value, str | int | bool) and str(value) not in message
            )
            if carried:
                message = f"{message} ({carried})"

        await ocean.port_client.post_run_log(run, message, should_raise=False)

        await ocean.port_client.report_run_completed(
            run,
            success=True,
            message=message,
            status_label=status_label,
        )
