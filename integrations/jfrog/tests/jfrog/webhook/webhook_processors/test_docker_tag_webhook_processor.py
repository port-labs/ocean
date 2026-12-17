from typing import Any
from unittest.mock import AsyncMock, patch

from jfrog.webhook.webhook_processors.docker_tag_webhook_processor import (
    DockerTagWebhookProcessor,
)
from tests.helpers import resource_config, webhook_event

GET_RESOURCE = "jfrog.webhook.webhook_processors.docker_tag_webhook_processor.DockerTagExporter.get_resource"

DOCKER_PUSHED: dict[str, Any] = {
    "domain": "docker",
    "event_type": "pushed",
    "data": {
        "repo_key": "payments-docker-local",
        "path": "ledger/1.0/manifest.json",
        "name": "manifest.json",
        "image_name": "ledger",
        "tag": "1.0",
    },
    "subscription_key": "port-ocean-jfrog-docker",
}


def refreshed(get_tag: AsyncMock) -> list[tuple[str, str]]:
    return [(c.args[0].repo, c.args[0].path) for c in get_tag.await_args_list]


async def test_push_upserts_the_refetched_tag() -> None:
    tag = {"name": "payments-docker-local/ledger:1.0"}
    with patch(GET_RESOURCE, AsyncMock(return_value=tag)) as get_tag:
        results = await DockerTagWebhookProcessor(
            webhook_event(DOCKER_PUSHED)
        ).handle_event(DOCKER_PUSHED, resource_config("docker-tag"))
    assert refreshed(get_tag) == [("payments-docker-local", "ledger/1.0")]
    assert results.updated_raw_results == [tag]
    assert results.deleted_raw_results == []


async def test_promotion_refreshes_source_and_target_tags() -> None:
    # Payload shape captured from a live `docker/promoted` event.
    payload = {
        **DOCKER_PUSHED,
        "event_type": "promoted",
        "data": {
            **DOCKER_PUSHED["data"],
            "target_repo": "payments-docker-prod-local",
            "target_tag": "2.0",
        },
    }
    with patch(
        GET_RESOURCE,
        AsyncMock(side_effect=lambda o: {"name": f"{o.repo}/{o.path}"}),
    ) as get_tag:
        results = await DockerTagWebhookProcessor(webhook_event(payload)).handle_event(
            payload, resource_config("docker-tag")
        )
    assert refreshed(get_tag) == [
        ("payments-docker-local", "ledger/1.0"),
        ("payments-docker-prod-local", "ledger/2.0"),
    ]
    assert len(results.updated_raw_results) == 2


async def test_delete_removes_the_missing_tag() -> None:
    with patch(GET_RESOURCE, AsyncMock(return_value=None)):
        results = await DockerTagWebhookProcessor(
            webhook_event(DOCKER_PUSHED)
        ).handle_event(DOCKER_PUSHED, resource_config("docker-tag"))
    assert results.deleted_raw_results == [
        {"repo": "payments-docker-local", "imageName": "ledger", "tag": "1.0"}
    ]


async def test_event_outside_the_selector_is_ignored() -> None:
    results = await DockerTagWebhookProcessor(
        webhook_event(DOCKER_PUSHED)
    ).handle_event(
        DOCKER_PUSHED, resource_config("docker-tag", {"repositories": ["other"]})
    )
    assert results.updated_raw_results == results.deleted_raw_results == []


async def test_payload_needs_repo_and_path() -> None:
    payload = {**DOCKER_PUSHED, "data": {"repo_key": "r"}}
    event = webhook_event(payload)
    assert not await DockerTagWebhookProcessor(event).validate_payload(payload)
