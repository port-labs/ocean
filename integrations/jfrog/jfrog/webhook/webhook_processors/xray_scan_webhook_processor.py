from typing import cast

from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)

from jfrog.clients.client_factory import create_jfrog_client
from jfrog.core.exporters.docker_tag.live_events import XRAY_SCAN_LIVE_EVENTS
from jfrog.core.exporters.vulnerability import (
    ListVulnerabilityOptions,
    TagVulnerabilityOptions,
    VulnerabilityExporter,
)
from jfrog.core.registry import KIND_REGISTRY
from jfrog.helpers.constants import REMOTE_CACHE_SUFFIX
from jfrog.helpers.utils import is_tag_folder
from jfrog.kinds import ObjectKind
from jfrog.webhook.webhook_processors.abstract_webhook_processor import (
    JFrogAbstractWebhookProcessor,
)
from jfrog.webhook.webhook_processors.docker_tag_webhook_processor import refresh_tag


class XrayScanWebhookProcessor(JFrogAbstractWebhookProcessor):
    """Xray finished scanning a tag: refresh its issue counts and its
    vulnerabilities.

    Vulnerabilities that the new scan no longer reports are removed on the
    next resync, as the event doesn't say which ones went away.
    """

    live_events = XRAY_SCAN_LIVE_EVENTS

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
        if not await super().validate_payload(payload):
            return False
        resource = payload["data"].get("resource")
        return isinstance(resource, dict) and all(
            isinstance(resource.get(field), str) and resource.get(field)
            for field in ("repo", "path", "name")
        )

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        resource = payload["data"]["resource"]
        repo, folder = resource["repo"], resource["path"]
        if resource_config.kind != ObjectKind.VULNERABILITY:
            return await refresh_tag(resource_config, repo, folder)

        options = cast(
            ListVulnerabilityOptions,
            KIND_REGISTRY[ObjectKind.VULNERABILITY].build_options(resource_config),
        )
        # The vulnerability kind doesn't sync remote caches (see the resync).
        if repo.endswith(REMOTE_CACHE_SUFFIX) or (
            options.repositories and repo not in options.repositories
        ):
            return WebhookEventRawResults(
                updated_raw_results=[], deleted_raw_results=[]
            )
        findings = await VulnerabilityExporter(create_jfrog_client()).get_tag_findings(
            TagVulnerabilityOptions(
                repo=repo,
                manifest_path=f"{folder}/{resource['name']}",
                severities=options.severities,
            )
        )
        return WebhookEventRawResults(
            updated_raw_results=findings, deleted_raw_results=[]
        )
