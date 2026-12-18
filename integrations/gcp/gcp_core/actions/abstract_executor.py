from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor
from port_ocean.core.handlers.webhook.abstract_webhook_processor import (
    AbstractWebhookProcessor,
)
from port_ocean.core.models import IntegrationRun


class AbstractGCPExecutor(AbstractExecutor):
    """Base executor for GCP actions, so each action only implements `execute`.

    The credential is the integration's own, built once in `gcp_core.utils` and shared with the
    resync, so there is no client to hold here.
    """

    # `AbstractExecutor` only declares this as a type annotation rather than a class attribute, so
    # subclasses without a webhook rely on this default when `register_executor` reads it. The
    # annotated type keeps mypy happy where a subclass overrides it with a processor class.
    WEBHOOK_PROCESSOR_CLASS: type[AbstractWebhookProcessor] | None = None

    async def is_close_to_rate_limit(self, run: IntegrationRun) -> bool:
        """`aiplatform` publishes no quota headers, and the only limiter the integration builds
        paces Cloud Asset. Raising here would escape the run's error reporting."""
        return False

    async def get_remaining_seconds_until_rate_limit(
        self, run: IntegrationRun
    ) -> float:
        return 0.0
