from port_ocean.context.ocean import ocean

from jfrog.helpers.constants import WEBHOOK_PATH
from jfrog.webhook.webhook_processors.artifact_webhook_processor import (
    ArtifactWebhookProcessor,
)

# One processor per event domain declared in the kinds' live_events.py.
WEBHOOK_PROCESSORS = (ArtifactWebhookProcessor,)


def register_live_events() -> None:
    """Every subscription delivers to one static path; processors pick their
    events by domain and event type."""
    for processor in WEBHOOK_PROCESSORS:
        ocean.add_webhook_processor(WEBHOOK_PATH, processor)
