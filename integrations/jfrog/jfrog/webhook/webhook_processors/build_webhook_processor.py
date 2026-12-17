from typing import cast

from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)

from jfrog.clients.client_factory import create_jfrog_client
from jfrog.core.exporters.build import (
    BuildExporter,
    ListBuildOptions,
    SingleBuildOptions,
)
from jfrog.core.exporters.build.live_events import BUILD_LIVE_EVENTS
from jfrog.core.registry import KIND_REGISTRY
from jfrog.kinds import ObjectKind
from jfrog.webhook.webhook_processors.abstract_webhook_processor import (
    JFrogAbstractWebhookProcessor,
)


class BuildWebhookProcessor(JFrogAbstractWebhookProcessor):
    """Build uploaded, deleted and promoted events. The build is re-read so
    its run count, latest run and promotion status stay right; it is deleted
    once no run is left in the lookback window."""

    live_events = BUILD_LIVE_EVENTS

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        return [ObjectKind.BUILD]

    async def validate_payload(self, payload: EventPayload) -> bool:
        if not await super().validate_payload(payload):
            return False
        data = payload["data"]
        return bool(data.get("build_name") and data.get("build_repo"))

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        name, build_repo = payload["data"]["build_name"], payload["data"]["build_repo"]
        options = cast(
            ListBuildOptions,
            KIND_REGISTRY[ObjectKind.BUILD].build_options(resource_config),
        )
        build = await BuildExporter(create_jfrog_client()).get_resource(
            SingleBuildOptions(name=name, build_repo=build_repo, **options.model_dump())
        )
        if build:
            return WebhookEventRawResults(
                updated_raw_results=[build], deleted_raw_results=[]
            )
        return WebhookEventRawResults(
            updated_raw_results=[],
            deleted_raw_results=[{"name": name, "buildRepo": build_repo}],
        )
