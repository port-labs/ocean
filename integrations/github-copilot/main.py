from port_ocean.context.event import event
from port_ocean.context.ocean import ocean
from port_ocean.exceptions.context import EventContextNotFoundError
from clients.client_factory import create_github_client
from loguru import logger

from port_ocean.core.ocean_types import ASYNC_GENERATOR_RESYNC_TYPE

from kinds import ObjectKind


@ocean.on_resync(ObjectKind.ORGANIZATION_USAGE_METRICS)
async def on_resync_organization_usage_metrics(
    kind: str,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    github_client = create_github_client()
    if github_client.enterprise_name:
        logger.info(
            "Skipping organization-usage-metrics resync: integration is configured "
            "in enterprise mode. Use enterprise-usage-metrics instead."
        )
        return
    async for batch in github_client.fetch_organization_usage_metrics():
        yield batch


@ocean.on_resync(ObjectKind.USER_USAGE_METRICS)
@ocean.on_resync(ObjectKind.ORGANIZATION_USER_USAGE_METRICS)
async def on_resync_organization_user_usage_metrics(
    kind: str,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    github_client = create_github_client()
    if github_client.enterprise_name:
        logger.info(
            "Skipping organization-user-usage-metrics resync: integration is configured in "
            "enterprise mode. Use enterprise-user-usage-metrics instead."
        )
        return
    async for batch in github_client.fetch_users_usage_metrics():
        yield batch


@ocean.on_resync(ObjectKind.ENTERPRISE_USAGE_METRICS)
async def on_resync_enterprise_usage_metrics(
    kind: str,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    github_client = create_github_client()
    if not github_client.enterprise_name:
        logger.info(
            "Skipping enterprise-usage-metrics resync: integration is configured "
            "in organization mode. Use organization-usage-metrics instead."
        )
        return
    async for batch in github_client.fetch_enterprise_usage_metrics():
        yield batch


@ocean.on_resync(ObjectKind.ENTERPRISE_USER_USAGE_METRICS)
async def on_resync_enterprise_users_usage_metrics(
    kind: str,
) -> ASYNC_GENERATOR_RESYNC_TYPE:
    github_client = create_github_client()
    if not github_client.enterprise_name:
        logger.info(
            "Skipping enterprise-user-usage-metrics resync: integration is configured "
            "in organization mode. Use user-usage-metrics instead."
        )
        return
    async for batch in github_client.fetch_enterprise_users_usage_metrics():
        yield batch


AGENT_KINDS = {ObjectKind.COPILOT_AGENT_TASK, ObjectKind.COPILOT_AGENT_SESSION}


def _resync_syncs_both_agent_kinds() -> bool:
    """Whether the current resync syncs both agent kinds, so they can share one task listing."""
    try:
        kinds = {resource.kind for resource in event.port_app_config.resources}
    except (EventContextNotFoundError, ValueError):
        return False
    return AGENT_KINDS <= kinds


@ocean.on_resync(ObjectKind.COPILOT_AGENT_TASK)
async def on_resync_copilot_agent_tasks(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    github_client = create_github_client()
    async for tasks in github_client.fetch_copilot_agent_tasks(
        share_across_kinds=_resync_syncs_both_agent_kinds()
    ):
        logger.info(f"Received batch of {len(tasks)} Copilot agent tasks")
        yield tasks


@ocean.on_resync(ObjectKind.COPILOT_AGENT_SESSION)
async def on_resync_copilot_agent_sessions(kind: str) -> ASYNC_GENERATOR_RESYNC_TYPE:
    github_client = create_github_client()
    async for sessions in github_client.fetch_copilot_agent_sessions(
        share_across_kinds=_resync_syncs_both_agent_kinds()
    ):
        logger.info(f"Received batch of {len(sessions)} Copilot agent sessions")
        yield sessions


@ocean.on_resync_start()
async def on_resync_start() -> None:
    # Logins can change between resyncs, so look users up again each time.
    create_github_client().clear_user_cache()


@ocean.on_start()
async def on_start() -> None:
    github_client = create_github_client()
    mode = (
        f"enterprise mode (enterprise={github_client.enterprise_name})"
        if github_client.enterprise_name
        else "organization mode"
    )
    logger.info(f"Starting github-copilot integration in {mode}")
