from typing import cast

from port_ocean.core.handlers.port_app_config.models import ResourceConfig
from port_ocean.core.handlers.webhook.webhook_event import (
    EventPayload,
    WebhookEvent,
    WebhookEventRawResults,
)

from integration import BuildResourceConfig
from jfrog.clients.client_factory import ClientFactory
from jfrog.core.exporters import BuildExporter
from jfrog.core.options import BuildOptions
from jfrog.helpers.utils import ObjectKind
from jfrog.webhook.processors.base import JFrogAbstractWebhookProcessor


class BuildWebhookProcessor(JFrogAbstractWebhookProcessor):
    """Build uploaded, deleted and promoted events. The build is re-read so
    its run count, latest run and promotion status stay right; it is deleted
    once no run is left in the lookback window."""

    domain = "build"
    event_types = {"uploaded", "deleted", "promoted"}

    async def get_matching_kinds(self, event: WebhookEvent) -> list[str]:
        return [ObjectKind.BUILD]

    async def validate_payload(self, payload: EventPayload) -> bool:
        data = payload.get("data") or {}
        return bool(data.get("build_name") and data.get("build_repo"))

    async def handle_event(
        self, payload: EventPayload, resource_config: ResourceConfig
    ) -> WebhookEventRawResults:
        data = self.data(payload)
        selector = cast(BuildResourceConfig, resource_config).selector
        options = BuildOptions(
            lookback_days=selector.lookback_days, include_vcs=selector.include_vcs
        )
        build = await BuildExporter(ClientFactory.get_client()).get_single_resource(
            data["build_name"], data["build_repo"], options
        )
        if build:
            return WebhookEventRawResults(
                updated_raw_results=[build], deleted_raw_results=[]
            )
        return WebhookEventRawResults(
            updated_raw_results=[],
            deleted_raw_results=[
                {"name": data["build_name"], "buildRepo": data["build_repo"]}
            ],
        )
