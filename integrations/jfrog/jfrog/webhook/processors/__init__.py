from jfrog.webhook.processors.artifact import ArtifactWebhookProcessor
from jfrog.webhook.processors.build import BuildWebhookProcessor
from jfrog.webhook.processors.docker_tag import (
    DockerTagWebhookProcessor,
    XrayScanWebhookProcessor,
)

__all__ = [
    "ArtifactWebhookProcessor",
    "BuildWebhookProcessor",
    "DockerTagWebhookProcessor",
    "XrayScanWebhookProcessor",
]
