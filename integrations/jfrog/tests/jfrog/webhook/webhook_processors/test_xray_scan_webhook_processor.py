from typing import Any
from unittest.mock import AsyncMock, patch

from jfrog.core.exporters.vulnerability import TagVulnerabilityOptions
from jfrog.webhook.webhook_processors.xray_scan_webhook_processor import (
    XrayScanWebhookProcessor,
)
from tests.helpers import resource_config, webhook_event

GET_TAG = "jfrog.webhook.webhook_processors.docker_tag_webhook_processor.DockerTagExporter.get_resource"
GET_FINDINGS = "jfrog.webhook.webhook_processors.xray_scan_webhook_processor.VulnerabilityExporter.get_tag_findings"


def scan(repo: str = "r", path: str = "ledger/1.0") -> dict[str, Any]:
    return {
        "domain": "xray_scan_status",
        "event_type": "done",
        "data": {"resource": {"repo": repo, "path": path, "name": "manifest.json"}},
    }


async def test_scan_refreshes_the_tag() -> None:
    payload = scan()
    event = webhook_event(payload)
    assert await XrayScanWebhookProcessor(event).should_process_event(event)
    with patch(GET_TAG, AsyncMock(return_value={"name": "r/ledger:1.0"})) as get_tag:
        results = await XrayScanWebhookProcessor(event).handle_event(
            payload, resource_config("docker-tag")
        )
    [options] = get_tag.await_args_list[-1].args
    assert (options.repo, options.path) == ("r", "ledger/1.0")
    assert results.updated_raw_results == [{"name": "r/ledger:1.0"}]


async def test_scan_refreshes_the_vulnerabilities() -> None:
    payload = scan()
    event = webhook_event(payload)
    assert await XrayScanWebhookProcessor(event).get_matching_kinds(event) == [
        "docker-tag",
        "vulnerability",
    ]
    finding = {"name": "r/ledger:1.0/XRAY-1"}
    with patch(GET_FINDINGS, AsyncMock(return_value=[finding])) as get_findings:
        results = await XrayScanWebhookProcessor(event).handle_event(
            payload, resource_config("vulnerability")
        )
    get_findings.assert_awaited_once_with(
        TagVulnerabilityOptions(
            repo="r",
            manifest_path="ledger/1.0/manifest.json",
            severities=["Critical", "High"],
        )
    )
    assert results.updated_raw_results == [finding]
    assert results.deleted_raw_results == []


async def test_scan_of_a_remote_cache_adds_no_vulnerabilities() -> None:
    # The vulnerability resync doesn't cover remote caches.
    payload = scan("dockerhub-remote-cache", "library/nginx/1.27")
    with patch(GET_FINDINGS, AsyncMock(return_value=[{"name": "x"}])) as get_findings:
        results = await XrayScanWebhookProcessor(webhook_event(payload)).handle_event(
            payload, resource_config("vulnerability")
        )
    get_findings.assert_not_awaited()
    assert results.updated_raw_results == []


async def test_child_manifest_scan_is_ignored() -> None:
    # Multi-arch child manifests are not tags.
    event = webhook_event(scan(path="ledger/sha256:abc"))
    assert not await XrayScanWebhookProcessor(event).should_process_event(event)


async def test_payload_needs_repo_path_and_name() -> None:
    payload = scan()
    del payload["data"]["resource"]["name"]
    event = webhook_event(payload)
    assert not await XrayScanWebhookProcessor(event).validate_payload(payload)
