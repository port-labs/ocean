from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor
from port_ocean.core.handlers.webhook.abstract_webhook_processor import (
    AbstractWebhookProcessor,
)
from port_ocean.core.models import IntegrationRun


class AbstractGCPExecutor(AbstractExecutor):
    """Base executor for GCP actions, so each action only implements `execute`.

    The credential is the integration's own and there is no client to hold here.
    """

    WEBHOOK_PROCESSOR_CLASS: type[AbstractWebhookProcessor] | None = None

    async def is_close_to_rate_limit(self, run: IntegrationRun) -> bool:
        """`aiplatform` publishes no quota headers."""
        return False

    async def get_remaining_seconds_until_rate_limit(
        self, run: IntegrationRun
    ) -> float:
        return 0.0
