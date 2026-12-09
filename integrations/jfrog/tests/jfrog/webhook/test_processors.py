import hashlib
import hmac
import json
from typing import Any
from unittest.mock import AsyncMock, patch

from port_ocean.core.handlers.webhook.webhook_event import (
    WebhookEvent,
    WebhookRequestAdapter,
)

from integration import (
    ArtifactResourceConfig,
    BuildResourceConfig,
    DockerTagResourceConfig,
    VulnerabilityResourceConfig,
)
from jfrog.webhook.processors import (
    ArtifactWebhookProcessor,
    BuildWebhookProcessor,
    DockerTagWebhookProcessor,
    XrayScanWebhookProcessor,
)
from jfrog.webhook.processors.artifact import affected_paths

SECRET = "s3cret"  # matches tests/conftest.py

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


def event(payload: dict[str, Any], signature: str | None = "auto") -> WebhookEvent:
    body = json.dumps(payload).encode()
    if signature == "auto":
        signature = hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    headers = {"x-jfrog-event-auth": signature} if signature else {}
    return WebhookEvent(
        trace_id="t",
        payload=payload,
        headers=headers,
        original_request=WebhookRequestAdapter(raw_body=body, headers=headers),
    )


def resource(cls: Any, kind: str, selector: dict[str, Any] | None = None) -> Any:
    return cls(
        kind=kind,
        selector={"query": "true", **(selector or {})},
        port={"entity": {"mappings": {"identifier": ".x", "blueprint": '"b"'}}},
    )


async def test_signature_is_verified() -> None:
    good = event(DOCKER_PUSHED)
    assert await DockerTagWebhookProcessor(good).authenticate(
        good.payload, good.headers
    )

    bad = event(DOCKER_PUSHED, signature="0" * 64)
    assert not await DockerTagWebhookProcessor(bad).authenticate(
        bad.payload, bad.headers
    )

    unsigned = event(DOCKER_PUSHED, signature=None)
    assert not await DockerTagWebhookProcessor(unsigned).authenticate(
        unsigned.payload, unsigned.headers
    )


async def test_processors_route_by_domain_and_event_type() -> None:
    docker = event(DOCKER_PUSHED)
    assert await DockerTagWebhookProcessor(docker).should_process_event(docker)
    assert not await BuildWebhookProcessor(docker).should_process_event(docker)
    assert not await ArtifactWebhookProcessor(docker).should_process_event(docker)

    cached = event({**DOCKER_PUSHED, "domain": "artifact", "event_type": "cached"})
    assert not await ArtifactWebhookProcessor(cached).should_process_event(cached)


async def test_artifact_processor_skips_docker_layers() -> None:
    layer = event(
        {
            "domain": "artifact",
            "event_type": "deployed",
            "data": {"repo_key": "d", "path": "a/1/sha256__abc", "name": "sha256__abc"},
        }
    )
    assert not await ArtifactWebhookProcessor(layer).should_process_event(layer)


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


async def test_docker_push_upserts_refetched_tag() -> None:
    tag = {"name": "payments-docker-local/ledger:1.0"}
    with patch(
        "jfrog.webhook.processors.docker_tag.DockerTagExporter.get_single_resource",
        AsyncMock(return_value=tag),
    ) as get_tag:
        results = await DockerTagWebhookProcessor(event(DOCKER_PUSHED)).handle_event(
            DOCKER_PUSHED, resource(DockerTagResourceConfig, "dockerTag")
        )
    get_tag.assert_awaited_once_with("payments-docker-local", "ledger/1.0")
    assert results.updated_raw_results == [tag]
    assert results.deleted_raw_results == []


async def test_docker_promotion_refreshes_source_and_target_tags() -> None:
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
        "jfrog.webhook.processors.docker_tag.DockerTagExporter.get_single_resource",
        AsyncMock(side_effect=lambda repo, folder: {"name": f"{repo}/{folder}"}),
    ) as get_tag:
        results = await DockerTagWebhookProcessor(event(payload)).handle_event(
            payload, resource(DockerTagResourceConfig, "dockerTag")
        )
    assert [c.args for c in get_tag.await_args_list] == [
        ("payments-docker-local", "ledger/1.0"),
        ("payments-docker-prod-local", "ledger/2.0"),
    ]
    assert len(results.updated_raw_results) == 2


async def test_docker_delete_removes_missing_tag() -> None:
    with patch(
        "jfrog.webhook.processors.docker_tag.DockerTagExporter.get_single_resource",
        AsyncMock(return_value=None),
    ):
        results = await DockerTagWebhookProcessor(event(DOCKER_PUSHED)).handle_event(
            DOCKER_PUSHED, resource(DockerTagResourceConfig, "dockerTag")
        )
    assert results.deleted_raw_results == [
        {"repo": "payments-docker-local", "imageName": "ledger", "tag": "1.0"}
    ]


async def test_docker_event_outside_selector_is_ignored() -> None:
    results = await DockerTagWebhookProcessor(event(DOCKER_PUSHED)).handle_event(
        DOCKER_PUSHED,
        resource(DockerTagResourceConfig, "dockerTag", {"repositories": ["other"]}),
    )
    assert results.updated_raw_results == results.deleted_raw_results == []


async def test_xray_scan_refreshes_tag() -> None:
    payload = {
        "domain": "xray_scan_status",
        "event_type": "done",
        "data": {
            "resource": {"repo": "r", "path": "ledger/1.0", "name": "manifest.json"}
        },
    }
    scan = event(payload)
    assert await XrayScanWebhookProcessor(scan).should_process_event(scan)
    with patch(
        "jfrog.webhook.processors.docker_tag.DockerTagExporter.get_single_resource",
        AsyncMock(return_value={"name": "r/ledger:1.0"}),
    ) as get_tag:
        results = await XrayScanWebhookProcessor(scan).handle_event(
            payload, resource(DockerTagResourceConfig, "dockerTag")
        )
    get_tag.assert_awaited_once_with("r", "ledger/1.0")
    assert results.updated_raw_results == [{"name": "r/ledger:1.0"}]


async def test_xray_scan_refreshes_vulnerabilities() -> None:
    payload = {
        "domain": "xray_scan_status",
        "event_type": "done",
        "data": {
            "resource": {"repo": "r", "path": "ledger/1.0", "name": "manifest.json"}
        },
    }
    scan = event(payload)
    assert await XrayScanWebhookProcessor(scan).get_matching_kinds(scan) == [
        "dockerTag",
        "vulnerability",
    ]
    finding = {"name": "r/ledger:1.0/XRAY-1"}
    with patch(
        "jfrog.webhook.processors.docker_tag.VulnerabilityExporter.get_tag_findings",
        AsyncMock(return_value=[finding]),
    ) as get_findings:
        results = await XrayScanWebhookProcessor(scan).handle_event(
            payload, resource(VulnerabilityResourceConfig, "vulnerability")
        )
    get_findings.assert_awaited_once_with(
        "r", "ledger/1.0/manifest.json", ["Critical", "High"]
    )
    assert results.updated_raw_results == [finding]
    assert results.deleted_raw_results == []


async def test_artifact_delete() -> None:
    payload = {
        "domain": "artifact",
        "event_type": "deleted",
        "data": {"repo_key": "libs", "path": "com/a.jar", "name": "a.jar"},
    }
    with patch(
        "jfrog.webhook.processors.artifact.ArtifactExporter.get_single_resource",
        AsyncMock(return_value=None),
    ) as get_item:
        results = await ArtifactWebhookProcessor(event(payload)).handle_event(
            payload, resource(ArtifactResourceConfig, "artifact")
        )
    get_item.assert_awaited_once_with("libs", "com", "a.jar")
    assert results.deleted_raw_results == [
        {"repo": "libs", "path": "com", "name": "a.jar"}
    ]


async def test_build_upload_refetches_build() -> None:
    payload = {
        "domain": "build",
        "event_type": "uploaded",
        "data": {
            "build_name": "ledger",
            "build_number": "3",
            "build_repo": "payments-build-info",
        },
    }
    build = {"name": "ledger", "buildRepo": "payments-build-info"}
    with patch(
        "jfrog.webhook.processors.build.BuildExporter.get_single_resource",
        AsyncMock(return_value=build),
    ) as get_build:
        results = await BuildWebhookProcessor(event(payload)).handle_event(
            payload, resource(BuildResourceConfig, "build", {"lookbackDays": 30})
        )
    get_build.assert_awaited_once_with(
        "ledger", "payments-build-info", {"lookback_days": 30, "include_vcs": False}
    )
    assert results.updated_raw_results == [build]


async def test_xray_scan_of_remote_cache_adds_no_vulnerabilities() -> None:
    # The vulnerability resync doesn't cover remote caches.
    payload = {
        "domain": "xray_scan_status",
        "event_type": "done",
        "data": {
            "resource": {
                "repo": "dockerhub-remote-cache",
                "path": "library/nginx/1.27",
                "name": "manifest.json",
            }
        },
    }
    with patch(
        "jfrog.webhook.processors.docker_tag.VulnerabilityExporter.get_tag_findings",
        AsyncMock(return_value=[{"name": "x"}]),
    ) as get_findings:
        results = await XrayScanWebhookProcessor(event(payload)).handle_event(
            payload, resource(VulnerabilityResourceConfig, "vulnerability")
        )
    get_findings.assert_not_awaited()
    assert results.updated_raw_results == []


async def test_child_manifest_scan_is_ignored() -> None:
    # Multi-arch child manifests are not tags.
    payload = {
        "domain": "xray_scan_status",
        "event_type": "done",
        "data": {
            "resource": {
                "repo": "r",
                "path": "ledger/sha256:abc",
                "name": "manifest.json",
            }
        },
    }
    scan = event(payload)
    assert not await XrayScanWebhookProcessor(scan).should_process_event(scan)
