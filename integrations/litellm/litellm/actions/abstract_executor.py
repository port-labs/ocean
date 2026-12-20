from collections.abc import Iterator
from contextlib import contextmanager
from functools import cached_property

import httpx
from loguru import logger
from port_ocean.context.event import EventType, event_context
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor
from port_ocean.core.handlers.webhook.abstract_webhook_processor import (
    AbstractWebhookProcessor,
)
from port_ocean.core.models import IntegrationRun
from port_ocean.core.ocean_types import RAW_ITEM

from litellm.clients.client_factory import create_litellm_client
from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.actions.utils import resolve_requested_mcp_servers
from litellm.core.exporters.agent.exporter import (
    mcp_server_lookup,
    public_agent,
    resolve_mcp_servers,
    resolve_skills,
    skill_ids,
)
from litellm.helpers.exceptions import (
    InvalidTokenError,
    LitellmActionError,
    LitellmConfigError,
    LitellmResponseError,
    MissingScopeError,
)
from litellm.kinds import ObjectKind

# Failures the LiteLLM client raises for a request the proxy refused or could
# not answer, or when the integration config cannot build a client. Each
# becomes a LitellmActionError so Port shows the reason without a stack trace.
CLIENT_ERRORS = (
    httpx.HTTPError,
    LitellmConfigError,
    InvalidTokenError,
    MissingScopeError,
    LitellmResponseError,
)


@contextmanager
def litellm_errors(prefix: str, status_label: str) -> Iterator[None]:
    """Turn a failed LiteLLM call into an action error that names the step."""
    try:
        yield
    except CLIENT_ERRORS as error:
        raise LitellmActionError.from_error(error, prefix, status_label) from error


class AbstractLitellmExecutor(AbstractExecutor):
    """Base executor for LiteLLM actions.

    Every action finishes inside `execute`: LiteLLM sends no webhooks, so no
    action waits for one.
    """

    # `AbstractExecutor` only annotates this, and `register_executor` reads it.
    WEBHOOK_PROCESSOR_CLASS: type[AbstractWebhookProcessor] | None = None

    @cached_property
    def client(self) -> LiteLLMClient:
        # Resolved on first use, not at import, so the integration still starts
        # when actions are off or the config is incomplete. The factory is
        # cached too, so actions and the resync share one client.
        return create_litellm_client()

    async def is_close_to_rate_limit(self, run: IntegrationRun) -> bool:
        # LiteLLM sends no rate-limit headers on its management or A2A routes.
        return False

    async def get_remaining_seconds_until_rate_limit(
        self, run: IntegrationRun
    ) -> float:
        return 0.0

    async def resolve_mcp_servers(self, requested: list[str]) -> list[str] | None:
        """Return the server_id of each requested MCP server, or None for none.

        The servers are only listed when some are requested, so a key that
        cannot read them can still run the action without any.
        """
        if not requested:
            return None
        with litellm_errors("Could not list LiteLLM MCP servers", "Lookup failed"):
            lookup = await mcp_server_lookup(self.client)
        return resolve_requested_mcp_servers(requested, lookup)

    async def register_agent(self, agent: RAW_ITEM, run: IntegrationRun) -> None:
        """Upsert the agent into the catalog so Port shows it before the next resync.

        The agent goes through the same shaping as the resync. A failure here,
        including a key that cannot list MCP servers for the agent's
        relations, is logged and never fails the run: the change already
        happened in LiteLLM, and the next resync brings the catalog up to date.
        """
        shaped = public_agent(agent)
        if shaped is None:
            return
        try:
            # register_raw needs the port app config and an event type Port
            # accepts for entity upserts; the action-run context has neither.
            config = (
                await ocean.integration.port_app_config_handler.get_port_app_config(
                    use_cache=False
                )
            )
            if shaped.get("enabled") is False and not _syncs_disabled_agents(config):
                # The resync leaves disabled agents out under this mapping, so
                # writing one now would only be deleted again at the next sync.
                return
            lookup = (
                await mcp_server_lookup(self.client) if _has_mcp_servers(shaped) else {}
            )
            resolved = resolve_mcp_servers(shaped, lookup)
            if _has_skill_ids(resolved):
                # Same check as the resync, so an unknown id creates no empty
                # skill entity.
                resolved = resolve_skills(resolved, await skill_ids(self.client))
            async with event_context(EventType.HTTP_REQUEST, trigger_type="machine"):
                await ocean.register_raw(ObjectKind.AGENT, [resolved])
        except Exception as error:
            message = (
                "The agent changed in LiteLLM but could not be updated in Port "
                f"until the next resync: {error}"
            )
            logger.warning(message)
            await ocean.port_client.post_run_log(
                run, message, level="WARNING", should_raise=False
            )


def _syncs_disabled_agents(config: object) -> bool:
    resources = getattr(config, "resources", None) or []
    return any(
        resource.kind == ObjectKind.AGENT
        and getattr(resource.selector, "include_disabled", False) is True
        for resource in resources
    )


def _has_mcp_servers(agent: RAW_ITEM) -> bool:
    permission = agent.get("object_permission")
    return isinstance(permission, dict) and bool(permission.get("mcp_servers"))


def _has_skill_ids(agent: RAW_ITEM) -> bool:
    params = agent.get("litellm_params")
    return isinstance(params, dict) and bool(params.get("skill_ids"))
