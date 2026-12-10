from unittest.mock import AsyncMock, patch

from jfrog.webhook.webhook_processors.artifact_webhook_processor import (
    ArtifactWebhookProcessor,
    affected_paths,
)
from tests.helpers import resource_config, webhook_event

GET_RESOURCE = "jfrog.webhook.webhook_processors.artifact_webhook_processor.ArtifactExporter.get_resource"


async def test_docker_layers_are_skipped() -> None:
    layer = webhook_event(
        {
            "domain": "artifact",
            "event_type": "deployed",
            "data": {"repo_key": "d", "path": "a/1/sha256__abc", "name": "sha256__abc"},
        }
    )
    assert not await ArtifactWebhookProcessor(layer).should_process_event(layer)


async def test_payload_needs_repo_and_path() -> None:
    event = webhook_event({"domain": "artifact", "data": {"repo_key": "libs"}})
    assert not await ArtifactWebhookProcessor(event).validate_payload(event.payload)


def test_affected_paths_for_moves() -> None:
    data = {
        "repo_key": "a",
        "path": "x/f.txt",
        "source_repo_path": "b",
        "target_repo_path": "c/y/f.txt",
    }
    assert affected_paths(data) == {
        ("a", "x/f.txt"),
        ("b", "x/f.txt"),
        ("c", "y/f.txt"),
    }


async def test_deleted_artifact_is_removed() -> None:
    payload = {
        "domain": "artifact",
        "event_type": "deleted",
        "data": {"repo_key": "libs", "path": "com/a.jar", "name": "a.jar"},
    }
    with patch(GET_RESOURCE, AsyncMock(return_value=None)) as get_item:
        results = await ArtifactWebhookProcessor(webhook_event(payload)).handle_event(
            payload, resource_config("artifact")
        )
    [options] = get_item.await_args_list[-1].args
    assert (options.repo, options.path, options.name) == ("libs", "com", "a.jar")
    assert results.deleted_raw_results == [
        {"repo": "libs", "path": "com", "name": "a.jar"}
    ]


async def test_artifact_outside_selected_repositories_is_ignored() -> None:
    payload = {
        "domain": "artifact",
        "event_type": "deployed",
        "data": {"repo_key": "libs", "path": "a.jar", "name": "a.jar"},
    }
    with patch(GET_RESOURCE, AsyncMock()) as get_item:
        results = await ArtifactWebhookProcessor(webhook_event(payload)).handle_event(
            payload, resource_config("artifact", {"repositories": ["other"]})
        )
    get_item.assert_not_awaited()
    assert results.updated_raw_results == results.deleted_raw_results == []
