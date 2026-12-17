from port_ocean.context.ocean import ocean

from jfrog.helpers.constants import WEBHOOK_PATH
from jfrog.webhook.webhook_processors.artifact_webhook_processor import (
    ArtifactWebhookProcessor,
)
from jfrog.webhook.webhook_processors.build_webhook_processor import (
    BuildWebhookProcessor,
)
from jfrog.webhook.webhook_processors.docker_tag_webhook_processor import (
    DockerTagWebhookProcessor,
)
from jfrog.webhook.webhook_processors.xray_scan_webhook_processor import (
    XrayScanWebhookProcessor,
)

# One processor per event domain declared in the kinds' live_events.py.
WEBHOOK_PROCESSORS = (
    ArtifactWebhookProcessor,
    BuildWebhookProcessor,
    DockerTagWebhookProcessor,
    XrayScanWebhookProcessor,
)


def register_live_events() -> None:
    """Every subscription delivers to one static path; processors pick their
    events by domain and event type."""
    for processor in WEBHOOK_PROCESSORS:
        ocean.add_webhook_processor(WEBHOOK_PATH, processor)
