from typing import Any

from jfrog.webhook.webhook_processors.artifact_webhook_processor import (
    ArtifactWebhookProcessor,
)
from tests.helpers import webhook_event

DEPLOYED: dict[str, Any] = {
    "domain": "artifact",
    "event_type": "deployed",
    "data": {"repo_key": "libs-local", "path": "com/a.jar", "name": "a.jar"},
}


async def test_signature_is_verified() -> None:
    good = webhook_event(DEPLOYED)
    assert await ArtifactWebhookProcessor(good).authenticate(good.payload, good.headers)

    bad = webhook_event(DEPLOYED, signature="0" * 64)
    assert not await ArtifactWebhookProcessor(bad).authenticate(
        bad.payload, bad.headers
    )

    unsigned = webhook_event(DEPLOYED, signature=None)
    assert not await ArtifactWebhookProcessor(unsigned).authenticate(
        unsigned.payload, unsigned.headers
    )


async def test_processors_route_by_domain_and_event_type() -> None:
    deployed = webhook_event(DEPLOYED)
    assert await ArtifactWebhookProcessor(deployed).should_process_event(deployed)

    docker = webhook_event({**DEPLOYED, "domain": "docker", "event_type": "pushed"})
    assert not await ArtifactWebhookProcessor(docker).should_process_event(docker)

    cached = webhook_event({**DEPLOYED, "event_type": "cached"})
    assert not await ArtifactWebhookProcessor(cached).should_process_event(cached)


async def test_payload_without_data_is_invalid() -> None:
    event = webhook_event({"domain": "artifact", "event_type": "deployed"})
    assert not await ArtifactWebhookProcessor(event).validate_payload(event.payload)
