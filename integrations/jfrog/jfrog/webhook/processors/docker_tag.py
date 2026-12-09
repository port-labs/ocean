from typing import cast

from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)

from integration import DockerTagResourceConfig, VulnerabilityResourceConfig
from jfrog.clients.client_factory import ClientFactory
from jfrog.core.exporters import DockerTagExporter, VulnerabilityExporter
from jfrog.helpers.utils import (
    REMOTE_CACHE_SUFFIX,
    ObjectKind,
    is_tag_folder,
    split_image_path,
)
from jfrog.webhook.processors.base import JFrogAbstractWebhookProcessor


async def refresh_tag(
    resource_config: ResourceConfig, repo: str, folder: str
) -> WebhookEventRawResults:
    """Re-read the tag in ``repo/folder`` (``image/tag``): upsert it, or
    delete it when it no longer exists."""
    selector = cast(DockerTagResourceConfig, resource_config).selector
    if (
        not is_tag_folder(folder)
        or (selector.repositories and repo not in selector.repositories)
        or (repo.endswith(REMOTE_CACHE_SUFFIX) and not selector.include_remote_cache)
    ):
        return WebhookEventRawResults(updated_raw_results=[], deleted_raw_results=[])

    tag = await DockerTagExporter(ClientFactory.get_client()).get_single_resource(
        repo, folder
    )
    if tag:
        return WebhookEventRawResults(updated_raw_results=[tag], deleted_raw_results=[])
    image, tag_name = split_image_path(folder)
    return WebhookEventRawResults(
        updated_raw_results=[],
        deleted_raw_results=[{"repo": repo, "imageName": image, "tag": tag_name}],
    )


class DockerTagWebhookProcessor(JFrogAbstractWebhookProcessor):
    """Docker pushed, deleted and promoted events."""

    domain = "docker"
    event_types = {"pushed", "deleted", "promoted"}

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        return [ObjectKind.DOCKER_TAG]

    async def validate_payload(self, payload: EventPayload) -> bool:
        data = payload.get("data") or {}
        return bool(data.get("repo_key") and data.get("path"))

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        data = self.data(payload)
        # `path` is `image/tag/manifest.json`; the tag is its folder.
        tags = [(data["repo_key"], data["path"].rpartition("/")[0])]
        # A promotion names the source tag in `path` and the new copy (or the
        # moved tag) in `target_repo`/`target_tag`.
        if data.get("target_repo"):
            image = data.get("image_name") or split_image_path(tags[0][1])[0]
            target_tag = data.get("target_tag") or data.get("tag")
            tags.append((data["target_repo"], f"{image}/{target_tag}"))

        results = WebhookEventRawResults(updated_raw_results=[], deleted_raw_results=[])
        for repo, folder in dict.fromkeys(tags):
            found = await refresh_tag(resource_config, repo, folder)
            results.updated_raw_results.extend(found.updated_raw_results)
            results.deleted_raw_results.extend(found.deleted_raw_results)
        return results


class XrayScanWebhookProcessor(JFrogAbstractWebhookProcessor):
    """Xray finished scanning a tag: refresh its issue counts and its
    vulnerabilities.

    Vulnerabilities that the new scan no longer reports are removed on the
    next resync, as the event doesn't say which ones went away.
    """

    domain = "xray_scan_status"
    event_types = {"done"}

    async def should_process_event(self, event: WebhookEvent) -> bool:
        resource = (event.payload.get("data") or {}).get("resource") or {}
        return (
            await super().should_process_event(event)
            and str(resource.get("name", "")).endswith("manifest.json")
            and is_tag_folder(str(resource.get("path", "")))
        )

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        return [ObjectKind.DOCKER_TAG, ObjectKind.VULNERABILITY]

    async def validate_payload(self, payload: EventPayload) -> bool:
        resource = (payload.get("data") or {}).get("resource") or {}
        return bool(resource.get("repo") and resource.get("path"))

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        resource = self.data(payload)["resource"]
        repo, folder = resource["repo"], resource["path"]
        if resource_config.kind != ObjectKind.VULNERABILITY:
            return await refresh_tag(resource_config, repo, folder)

        selector = cast(VulnerabilityResourceConfig, resource_config).selector
        # The vulnerability kind doesn't sync remote caches (see the resync).
        if repo.endswith(REMOTE_CACHE_SUFFIX) or (
            selector.repositories and repo not in selector.repositories
        ):
            return WebhookEventRawResults(
                updated_raw_results=[], deleted_raw_results=[]
            )
        findings = await VulnerabilityExporter(
            ClientFactory.get_client()
        ).get_tag_findings(
            repo, f"{folder}/{resource['name']}", list(selector.severities)
        )
        return WebhookEventRawResults(
            updated_raw_results=findings, deleted_raw_results=[]
        )
