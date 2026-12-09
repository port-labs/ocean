from typing import Any

from jfrog.webhook.webhook_processors.artifact_webhook_processor import (
    ArtifactWebhookProcessor,
)
from jfrog.webhook.webhook_processors.build_webhook_processor import (
    BuildWebhookProcessor,
)
from jfrog.webhook.webhook_processors.docker_tag_webhook_processor import (
    DockerTagWebhookProcessor,
)
from tests.helpers import webhook_event

DOCKER_PUSHED: dict[str, Any] = {
    "domain": "docker",
    "event_type": "pushed",
    "data": {"repo_key": "r", "path": "ledger/1.0/manifest.json"},
}


async def test_signature_is_verified() -> None:
    good = webhook_event(DOCKER_PUSHED)
    assert await DockerTagWebhookProcessor(good).authenticate(
        good.payload, good.headers
    )

    bad = webhook_event(DOCKER_PUSHED, signature="0" * 64)
    assert not await DockerTagWebhookProcessor(bad).authenticate(
        bad.payload, bad.headers
    )

    unsigned = webhook_event(DOCKER_PUSHED, signature=None)
    assert not await DockerTagWebhookProcessor(unsigned).authenticate(
        unsigned.payload, unsigned.headers
    )


async def test_processors_route_by_domain_and_event_type() -> None:
    docker = webhook_event(DOCKER_PUSHED)
    assert await DockerTagWebhookProcessor(docker).should_process_event(docker)
    assert not await BuildWebhookProcessor(docker).should_process_event(docker)
    assert not await ArtifactWebhookProcessor(docker).should_process_event(docker)

    cached = webhook_event(
        {**DOCKER_PUSHED, "domain": "artifact", "event_type": "cached"}
    )
    assert not await ArtifactWebhookProcessor(cached).should_process_event(cached)


async def test_payload_without_data_is_invalid() -> None:
    event = webhook_event({"domain": "docker", "event_type": "pushed"})
    assert not await DockerTagWebhookProcessor(event).validate_payload(event.payload)
