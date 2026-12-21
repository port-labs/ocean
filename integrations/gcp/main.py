import os
import tempfile
import typing
from datetime import datetime

from gcp_core.webhook.registry import register_webhook_processors
from google.api_core.exceptions import PermissionDenied
from loguru import logger

import gcp_core.clients as clients
from port_ocean.context.ocean import ocean
from port_ocean.core.incremental.cursor_context import active_incremental_cursor
from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE
from port_ocean.core.probe import ProbeContext
from port_ocean.utils.signal import signal_handler

from gcp_core.audit_log import get_projects_in_scope
from gcp_core.cloud_function.resync import resync_cloud_function_resources
from gcp_core.overrides import (
    GCPAgentRegistrySelector,
    GCPAgentRuntimeSelector,
    GCPAgentEnvironmentSelector,
    GCPAgentPolicySelector,
    GCPAgentTaskSelector,
    GCPAgentSessionSelector,
    GCPAgentSkillSelector,
    GCPCloudFunctionResourceConfig,
    GCPCloudResourceSelector,
    GCPIamPolicySelector,
)
from gcp_core.probe.probe import GcpPermissionProbe
from gcp_core.search.agent_usage import enrich_with_usage
from gcp_core.search.iterators import iterate_per_project
from gcp_core.search.resource_searches import (
    enrich_with_revisions,
    list_all_agent_environments_per_project,
    list_all_agent_policies_per_project,
    list_all_agent_tasks_per_project,
    list_all_agent_sessions_per_project,
    list_all_agent_skills_per_project,
    list_all_mcp_servers_per_project,
    list_all_registry_agents_per_project,
    list_all_subscriptions_per_project,
    list_all_topics_per_project,
    search_all_folders,
    search_all_organizations,
    search_all_iam_policies_per_project,
    search_all_resources,
)
from gcp_core.utils import (
    AssetTypesWithSpecialHandling,
    get_current_resource_config,
    get_credentials_json,
    resolve_request_controllers,
)


async def _resolve_resync_method_for_resource(
    kind: str,
    cursor: datetime | None,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Which API this kind is fetched from, over the projects `cursor` puts in scope.

    The folder and organization arms have no project dimension, so they ignore the
    cursor and re-read in full on every run.
    """
    match kind:
        case AssetTypesWithSpecialHandling.TOPIC:
            topic_rate_limiter, _ = await resolve_request_controllers(kind)
            return iterate_per_project(
                list_all_topics_per_project,
                get_projects_in_scope(cursor),
                asset_type=kind,
                rate_limiter=topic_rate_limiter,
            )
        case AssetTypesWithSpecialHandling.SUBSCRIPTION:
            subscription_rate_limiter, _ = await resolve_request_controllers(kind)
            return iterate_per_project(
                list_all_subscriptions_per_project,
                get_projects_in_scope(cursor),
                asset_type=kind,
                rate_limiter=subscription_rate_limiter,
            )
        case AssetTypesWithSpecialHandling.FOLDER:
            return search_all_folders()
        case AssetTypesWithSpecialHandling.ORGANIZATION:
            return search_all_organizations()
        case AssetTypesWithSpecialHandling.PROJECT:
            # The project objects *are* this kind's entities, so the scope is the answer
            # rather than something to fetch over.
            return get_projects_in_scope(cursor)
        case _:
            asset_rate_limiter, asset_semaphore = await resolve_request_controllers(
                kind
            )
            return iterate_per_project(
                search_all_resources,
                get_projects_in_scope(cursor),
                asset_type=kind,
                rate_limiter=asset_rate_limiter,
                semaphore=asset_semaphore,
            )


@ocean.on_start()
async def setup_application_default_credentials() -> None:
    signal_handler.register(clients.close)

    if not ocean.integration_config["encoded_adc_configuration"]:
        logger.info(
            "Using integration's environment Application Default Credentials configuration"
        )
        return
    credentials_json = get_credentials_json()

    with tempfile.NamedTemporaryFile(delete=False, suffix=".json") as temp_file:
        temp_file.write(credentials_json.encode("utf-8"))
        credentials_path = temp_file.name

    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = credentials_path
    logger.info("Created Application Default Credentials configuration")


@ocean.on_probe()
async def probe(context: ProbeContext) -> ProbeContext:
    logger.info(
        f"Probing GCP permissions for {len(context.available_kinds)} resource kinds"
    )
    await setup_application_default_credentials()
    await GcpPermissionProbe(context).run()
    return context


@ocean.on_resync(kind=AssetTypesWithSpecialHandling.FOLDER)
async def resync_folders(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    async for batch in search_all_folders():
        yield batch


@ocean.on_resync(kind=AssetTypesWithSpecialHandling.ORGANIZATION)
async def resync_organizations(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    async for batch in search_all_organizations():
        yield batch


@ocean.on_incremental_resync(kind=AssetTypesWithSpecialHandling.PROJECT)
@ocean.on_resync(kind=AssetTypesWithSpecialHandling.PROJECT)
async def resync_projects(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    async for batch in get_projects_in_scope(active_incremental_cursor()):
        yield batch


@ocean.on_incremental_resync(kind=AssetTypesWithSpecialHandling.REASONING_ENGINE)
@ocean.on_resync(kind=AssetTypesWithSpecialHandling.REASONING_ENGINE)
async def resync_agent_runtimes(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Cloud Asset listing plus the opt-in usage lookups.

    The handler exists for the selector; without the usage flags the generic path serves
    this kind unchanged.
    """
    selector = typing.cast(
        GCPAgentRuntimeSelector, get_current_resource_config().selector
    )
    rate_limiter, semaphore = await resolve_request_controllers(kind)
    async for batch in iterate_per_project(
        search_all_resources,
        get_projects_in_scope(active_incremental_cursor()),
        asset_type=kind,
        rate_limiter=rate_limiter,
        semaphore=semaphore,
    ):
        await enrich_with_revisions(
            batch, rate_limiter, include_revisions=selector.include_revisions
        )
        await enrich_with_usage(
            batch,
            include_request_metrics=selector.include_request_metrics,
            include_token_usage=selector.include_token_usage,
            lookback_hours=selector.usage_lookback_hours,
        )
        yield batch


@ocean.on_resync(kind=AssetTypesWithSpecialHandling.REGISTRY_AGENT)
async def resync_registry_agents(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    """Full resync only. An agent published into the registry of an otherwise quiet
    project leaves no Cloud Audit Logs entry for the incremental cursor to select.
    """
    selector = typing.cast(
        GCPAgentRegistrySelector, get_current_resource_config().selector
    )
    rate_limiter, _ = await resolve_request_controllers(kind)
    async for batch in iterate_per_project(
        list_all_registry_agents_per_project,
        get_projects_in_scope(None),
        asset_type=kind,
        rate_limiter=rate_limiter,
        locations=selector.locations,
        listing_filter=selector.filter,
    ):
        yield batch


@ocean.on_resync(kind=AssetTypesWithSpecialHandling.MCP_SERVER)
async def resync_mcp_servers(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = typing.cast(
        GCPAgentRegistrySelector, get_current_resource_config().selector
    )
    rate_limiter, _ = await resolve_request_controllers(kind)
    async for batch in iterate_per_project(
        list_all_mcp_servers_per_project,
        get_projects_in_scope(None),
        asset_type=kind,
        rate_limiter=rate_limiter,
        locations=selector.locations,
        listing_filter=selector.filter,
    ):
        yield batch


@ocean.on_resync(kind=AssetTypesWithSpecialHandling.AGENT_SESSION)
async def resync_agent_sessions(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = typing.cast(
        GCPAgentSessionSelector, get_current_resource_config().selector
    )
    rate_limiter, _ = await resolve_request_controllers(kind)
    async for batch in iterate_per_project(
        list_all_agent_sessions_per_project,
        get_projects_in_scope(None),
        asset_type=kind,
        rate_limiter=rate_limiter,
        listing_filter=selector.filter,
    ):
        yield batch


@ocean.on_resync(kind=AssetTypesWithSpecialHandling.AGENT_SKILL)
async def resync_agent_skills(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = typing.cast(
        GCPAgentSkillSelector, get_current_resource_config().selector
    )
    rate_limiter, _ = await resolve_request_controllers(kind)
    async for batch in iterate_per_project(
        list_all_agent_skills_per_project,
        get_projects_in_scope(None),
        asset_type=kind,
        rate_limiter=rate_limiter,
        locations=selector.locations,
    ):
        yield batch


@ocean.on_resync(kind=AssetTypesWithSpecialHandling.AGENT_ENVIRONMENT)
async def resync_agent_environments(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = typing.cast(
        GCPAgentEnvironmentSelector, get_current_resource_config().selector
    )
    rate_limiter, _ = await resolve_request_controllers(kind)
    async for batch in iterate_per_project(
        list_all_agent_environments_per_project,
        get_projects_in_scope(None),
        asset_type=kind,
        rate_limiter=rate_limiter,
        listing_filter=selector.filter,
    ):
        yield batch


@ocean.on_resync(kind=AssetTypesWithSpecialHandling.AGENT_POLICY)
async def resync_agent_policies(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = typing.cast(
        GCPAgentPolicySelector, get_current_resource_config().selector
    )
    rate_limiter, _ = await resolve_request_controllers(kind)
    async for batch in iterate_per_project(
        list_all_agent_policies_per_project,
        get_projects_in_scope(None),
        asset_type=kind,
        rate_limiter=rate_limiter,
        locations=selector.locations,
    ):
        yield batch


@ocean.on_resync(kind=AssetTypesWithSpecialHandling.AGENT_TASK)
async def resync_agent_tasks(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = typing.cast(GCPAgentTaskSelector, get_current_resource_config().selector)
    rate_limiter, _ = await resolve_request_controllers(kind)
    async for batch in iterate_per_project(
        list_all_agent_tasks_per_project,
        get_projects_in_scope(None),
        asset_type=kind,
        rate_limiter=rate_limiter,
        listing_filter=selector.filter,
    ):
        yield batch


@ocean.on_incremental_resync(kind=AssetTypesWithSpecialHandling.TOPIC)
@ocean.on_resync(kind=AssetTypesWithSpecialHandling.TOPIC)
async def resync_topics(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    topic_rate_limiter, _ = await resolve_request_controllers(kind)
    async for batch in iterate_per_project(
        list_all_topics_per_project,
        get_projects_in_scope(active_incremental_cursor()),
        asset_type=kind,
        topic_rate_limiter=topic_rate_limiter,
    ):
        yield batch


@ocean.on_incremental_resync(kind=AssetTypesWithSpecialHandling.SUBSCRIPTION)
@ocean.on_resync(kind=AssetTypesWithSpecialHandling.SUBSCRIPTION)
async def resync_subscriptions(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    topic_rate_limiter, _ = await resolve_request_controllers(kind)
    async for batch in iterate_per_project(
        list_all_subscriptions_per_project,
        get_projects_in_scope(active_incremental_cursor()),
        asset_type=kind,
        topic_rate_limiter=topic_rate_limiter,
    ):
        yield batch


@ocean.on_resync(kind=AssetTypesWithSpecialHandling.CLOUD_FUNCTION)
async def resync_cloud_function(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    config = typing.cast(GCPCloudFunctionResourceConfig, get_current_resource_config())
    integration_id = getattr(ocean.config.integration, "identifier", "gcp-integration")
    agent = f"gcp/{integration_id}"
    secrets = ocean.integration_config.get("cloud_function_secret", {})
    async for page in resync_cloud_function_resources(config, agent, secrets):
        yield page


@ocean.on_incremental_resync()
@ocean.on_resync()
async def resync_resources(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    if kind in AssetTypesWithSpecialHandling:
        logger.debug("Kind already has a specific handling, skipping")
        return
    asset_rate_limiter, asset_semaphore = await resolve_request_controllers(kind)
    async for batch in iterate_per_project(
        search_all_resources,
        get_projects_in_scope(active_incremental_cursor()),
        asset_type=kind,
        rate_limiter=asset_rate_limiter,
        semaphore=asset_semaphore,
    ):
        yield batch


@ocean.on_incremental_resync(kind=AssetTypesWithSpecialHandling.CLOUD_RESOURCE)
@ocean.on_resync(kind=AssetTypesWithSpecialHandling.CLOUD_RESOURCE)
async def resync_cloud_resources(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    resource_kinds = typing.cast(
        GCPCloudResourceSelector, get_current_resource_config().selector
    ).resource_kinds
    cursor = active_incremental_cursor()
    for resource_kind in resource_kinds:
        logger.info(
            f"Found Cloud Resource kind {resource_kind}, finding relevant resources.."
        )
        iterator_resync_method = await _resolve_resync_method_for_resource(
            resource_kind, cursor
        )
        async for resources_batch in iterator_resync_method:
            yield resources_batch


@ocean.on_incremental_resync(kind=AssetTypesWithSpecialHandling.IAM_POLICY)
@ocean.on_resync(kind=AssetTypesWithSpecialHandling.IAM_POLICY)
async def resync_iam_policies(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    selector = typing.cast(GCPIamPolicySelector, get_current_resource_config().selector)
    rate_limiter, semaphore = await resolve_request_controllers(kind)
    # None on a full resync, which is the run with a delete phase to protect
    cursor = active_incremental_cursor()
    try:
        async for batch in iterate_per_project(
            search_all_iam_policies_per_project,
            get_projects_in_scope(cursor),
            asset_type=kind,
            asset_types=selector.asset_types,
            policy_query=selector.policy_query,
            rate_limiter=rate_limiter,
            semaphore=semaphore,
        ):
            yield batch

    except ExceptionGroup as project_errors:
        _, not_denied = project_errors.split(PermissionDenied)
        if not_denied is not None or cursor is None:
            raise
        logger.error(
            f"Service account doesn't have permissions to search IAM policies within "
            f"{len(project_errors.exceptions)} project(s) for kind {kind}. "
            "Grant cloudasset.assets.searchAllIamPolicies on every project in scope. "
            "Each project is named in the errors above, and their grants are not "
            "refreshed until the next full resync"
        )


register_webhook_processors()
