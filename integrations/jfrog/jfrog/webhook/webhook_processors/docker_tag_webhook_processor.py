from typing import cast

from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)

from jfrog.clients.client_factory import create_jfrog_client
from jfrog.core.exporters.docker_tag import (
    DockerTagExporter,
    ListDockerTagOptions,
    SingleDockerTagOptions,
)
from jfrog.core.exporters.docker_tag.live_events import DOCKER_LIVE_EVENTS
from jfrog.core.registry import KIND_REGISTRY
from jfrog.helpers.constants import REMOTE_CACHE_SUFFIX
from jfrog.helpers.utils import is_tag_folder, split_image_path
from jfrog.kinds import ObjectKind
from jfrog.webhook.webhook_processors.abstract_webhook_processor import (
    JFrogAbstractWebhookProcessor,
)


async def refresh_tag(
    resource_config: ResourceConfig, repo: str, folder: str
) -> WebhookEventRawResults:
    """Re-read the tag in ``repo/folder`` (``image/tag``): upsert it, or
    delete it when it no longer exists."""
    options = cast(
        ListDockerTagOptions,
        KIND_REGISTRY[ObjectKind.DOCKER_TAG].build_options(resource_config),
    )
    if (
        not is_tag_folder(folder)
        or (options.repositories and repo not in options.repositories)
        or (repo.endswith(REMOTE_CACHE_SUFFIX) and not options.include_remote_cache)
    ):
        return WebhookEventRawResults(updated_raw_results=[], deleted_raw_results=[])

    tag = await DockerTagExporter(create_jfrog_client()).get_resource(
        SingleDockerTagOptions(repo=repo, path=folder, enrichments=options.enrichments)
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

    live_events = DOCKER_LIVE_EVENTS

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        return [ObjectKind.DOCKER_TAG]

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
        data = payload["data"]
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
