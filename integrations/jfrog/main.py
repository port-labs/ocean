from typing import cast

from loguru import logger
from port_ocean.context.event import event
from port_ocean.context.ocean import ocean
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from integration import (
    ArtifactResourceConfig,
    BuildResourceConfig,
    DockerTagResourceConfig,
    ProjectResourceConfig,
    VulnerabilityResourceConfig,
)
from jfrog.clients.client_factory import ClientFactory
from jfrog.core.exporters import (
    ArtifactExporter,
    BuildExporter,
    DockerTagExporter,
    ProjectExporter,
    RepositoryExporter,
    VulnerabilityExporter,
)
from jfrog.core.options import (
    ArtifactOptions,
    BuildOptions,
    DockerTagOptions,
    ProjectOptions,
    VulnerabilityOptions,
)
from jfrog.helpers.utils import ObjectKind
from jfrog.webhook.processors import (
    ArtifactWebhookProcessor,
    BuildWebhookProcessor,
    DockerTagWebhookProcessor,
    XrayScanWebhookProcessor,
)
from jfrog.webhook.subscriptions import (
    desired_subscriptions,
    reconcile_subscriptions,
)

WEBHOOK_PATH = "/webhook"


@ocean.on_resync(ObjectKind.PROJECT)
async def resync_projects(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = cast(ProjectResourceConfig, event.resource_config).selector
    options = ProjectOptions(include_members=selector.include_members)
    async for batch in ProjectExporter(
        ClientFactory.get_client()
    ).get_paginated_resources(options):
        logger.info(f"Yielding {len(batch)} JFrog projects")
        yield batch


@ocean.on_resync(ObjectKind.REPOSITORY)
async def resync_repositories(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    async for batch in RepositoryExporter(
        ClientFactory.get_client()
    ).get_paginated_resources():
        logger.info(f"Yielding {len(batch)} JFrog repositories")
        yield batch


@ocean.on_resync(ObjectKind.BUILD)
async def resync_builds(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = cast(BuildResourceConfig, event.resource_config).selector
    options = BuildOptions(
        lookback_days=selector.lookback_days, include_vcs=selector.include_vcs
    )
    async for batch in BuildExporter(
        ClientFactory.get_client()
    ).get_paginated_resources(options):
        logger.info(f"Yielding {len(batch)} JFrog builds")
        yield batch


@ocean.on_resync(ObjectKind.DOCKER_TAG)
async def resync_docker_tags(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = cast(DockerTagResourceConfig, event.resource_config).selector
    options = DockerTagOptions(
        include_remote_cache=selector.include_remote_cache,
        repositories=selector.repositories,
    )
    async for batch in DockerTagExporter(
        ClientFactory.get_client()
    ).get_paginated_resources(options):
        logger.info(f"Yielding {len(batch)} JFrog Docker tags")
        yield batch


@ocean.on_resync(ObjectKind.ARTIFACT)
async def resync_artifacts(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = cast(ArtifactResourceConfig, event.resource_config).selector
    options = ArtifactOptions(
        modified_since_days=selector.modified_since_days,
        repositories=selector.repositories,
    )
    async for batch in ArtifactExporter(
        ClientFactory.get_client()
    ).get_paginated_resources(options):
        logger.info(f"Yielding {len(batch)} JFrog artifacts")
        yield batch


@ocean.on_resync(ObjectKind.VULNERABILITY)
async def resync_vulnerabilities(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = cast(VulnerabilityResourceConfig, event.resource_config).selector
    options = VulnerabilityOptions(
        severities=list(selector.severities),
        repositories=selector.repositories,
    )
    async for batch in VulnerabilityExporter(
        ClientFactory.get_client()
    ).get_paginated_resources(options):
        logger.info(f"Yielding {len(batch)} JFrog vulnerabilities")
        yield batch


@ocean.on_start()
async def on_start() -> None:
    logger.info("Starting JFrog integration")
    if ocean.event_listener_type == "ONCE":
        logger.info("Skipping webhook subscriptions because the event listener is ONCE")
        return
    config = ocean.integration_config
    if not config.get("manage_webhooks", True):
        logger.info("manageWebhooks is off; skipping webhook subscriptions")
        return
    # A stray space in OCEAN__BASE_URL would end up in the subscription URL.
    base_url = (ocean.app.base_url or "").strip().rstrip("/")
    if not base_url:
        logger.warning("No base URL is set; skipping webhook subscriptions")
        return

    if not config.get("webhook_secret"):
        logger.warning(
            "No webhookSecret is set: JFrog events will be accepted unsigned."
        )
    integration_id = ocean.config.integration.identifier
    desired = desired_subscriptions(
        integration_id,
        webhook_url=f"{base_url}/integration{WEBHOOK_PATH}",
        secret=config.get("webhook_secret"),
        projects=config.get("webhook_projects") or None,
    )
    await reconcile_subscriptions(ClientFactory.get_client(), integration_id, desired)


ocean.add_webhook_processor(WEBHOOK_PATH, ArtifactWebhookProcessor)
ocean.add_webhook_processor(WEBHOOK_PATH, DockerTagWebhookProcessor)
ocean.add_webhook_processor(WEBHOOK_PATH, XrayScanWebhookProcessor)
ocean.add_webhook_processor(WEBHOOK_PATH, BuildWebhookProcessor)
