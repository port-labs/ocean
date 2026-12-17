from typing import Any, cast

from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)

from jfrog.clients.client_factory import create_jfrog_client
from jfrog.core.exporters.artifact import (
    ArtifactExporter,
    ListArtifactOptions,
    SingleArtifactOptions,
)
from jfrog.core.exporters.artifact.live_events import ARTIFACT_LIVE_EVENTS
from jfrog.core.registry import KIND_REGISTRY
from jfrog.helpers.constants import REMOTE_CACHE_SUFFIX
from jfrog.kinds import ObjectKind
from jfrog.webhook.webhook_processors.abstract_webhook_processor import (
    JFrogAbstractWebhookProcessor,
)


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
    (docker-tag covers images), remote-cache files and metadata folders."""
    name, path = data.get("name", ""), data.get("path", "")
    return not (
        name.startswith("sha256__")
        or name.endswith("manifest.json")
        or data.get("repo_key", "").endswith(REMOTE_CACHE_SUFFIX)
        or path.startswith(".")
    )


class ArtifactWebhookProcessor(JFrogAbstractWebhookProcessor):
    live_events = ARTIFACT_LIVE_EVENTS

    async def should_process_event(self, event: WebhookEvent) -> bool:
        return await super().should_process_event(event) and is_package_file(
            event.payload.get("data") or {}
        )

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        return [ObjectKind.ARTIFACT]

    async def validate_payload(self, payload: EventPayload) -> bool:
        if not await super().validate_payload(payload):
            return False
        data = payload["data"]
        return isinstance(data.get("repo_key"), str) and isinstance(
            data.get("path"), str
        )

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        options = cast(
            ListArtifactOptions,
            KIND_REGISTRY[ObjectKind.ARTIFACT].build_options(resource_config),
        )
        exporter = ArtifactExporter(create_jfrog_client())
        updated, deleted = [], []
        for repo, full_path in affected_paths(payload["data"]):
            if options.repositories and repo not in options.repositories:
                continue
            folder, _, name = full_path.rpartition("/")
            item = await exporter.get_resource(
                SingleArtifactOptions(
                    repo=repo,
                    path=folder or ".",
                    name=name,
                    enrichments=options.enrichments,
                )
            )
            if item:
                updated.append(item)
            else:
                deleted.append({"repo": repo, "path": folder or ".", "name": name})
        return WebhookEventRawResults(
            updated_raw_results=updated, deleted_raw_results=deleted
        )
