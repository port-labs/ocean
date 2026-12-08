from typing import Any, cast

from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)

from integration import ArtifactResourceConfig
from jfrog.clients.client_factory import ClientFactory
from jfrog.core.exporters import ArtifactExporter
from jfrog.helpers.utils import REMOTE_CACHE_SUFFIX, ObjectKind
from jfrog.webhook.processors.base import JFrogAbstractWebhookProcessor


def affected_paths(data: dict[str, Any]) -> set[tuple[str, str]]:
    """(repo, path-with-name) pairs an event touched. A move or copy also
    names the other side, as a repository or a repository path."""
    path = data["path"]
    paths = {(data["repo_key"], path)}
    for other in (data.get("source_repo_path"), data.get("target_repo_path")):
        if other:
            repo, _, other_path = other.partition("/")
            paths.add((repo, other_path or path))
    return paths


def is_package_file(data: dict[str, Any]) -> bool:
    """Skip what the artifact kind doesn't sync: Docker layers and manifests
    (dockerTag covers images), remote-cache files and metadata folders."""
    name, path = data.get("name", ""), data.get("path", "")
    return not (
        name.startswith("sha256__")
        or name.endswith("manifest.json")
        or data.get("repo_key", "").endswith(REMOTE_CACHE_SUFFIX)
        or path.startswith(".")
    )


class ArtifactWebhookProcessor(JFrogAbstractWebhookProcessor):
    domain = "artifact"
    event_types = {"deployed", "deleted", "moved", "copied"}

    async def should_process_event(self, event: WebhookEvent) -> bool:
        return await super().should_process_event(event) and is_package_file(
            event.payload.get("data") or {}
        )

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        return [ObjectKind.ARTIFACT]

    async def validate_payload(self, payload: EventPayload) -> bool:
        data = payload.get("data") or {}
        return bool(data.get("repo_key") and data.get("path"))

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        selector = cast(ArtifactResourceConfig, resource_config).selector
        exporter = ArtifactExporter(ClientFactory.get_client())
        updated, deleted = [], []
        for repo, full_path in affected_paths(self.data(payload)):
            if selector.repositories and repo not in selector.repositories:
                continue
            folder, _, name = full_path.rpartition("/")
            item = await exporter.get_single_resource(repo, folder or ".", name)
            if item:
                updated.append(item)
            else:
                deleted.append({"repo": repo, "path": folder or ".", "name": name})
        return WebhookEventRawResults(
            updated_raw_results=updated, deleted_raw_results=deleted
        )
