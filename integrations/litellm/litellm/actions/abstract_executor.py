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
from port_ocean.core.handlers.port_app_config.models import PortAppConfig
from port_ocean.exceptions.base import BaseOceanException

from litellm.clients.client_factory import create_litellm_client
from litellm.clients.http.litellm_client import LiteLLMClient
from litellm.actions.models import LiteLLMAgentDetail
from litellm.actions.utils import resolve_requested_mcp_servers
from litellm.config.resources import LitellmAgentResourceConfig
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

    async def resolve_mcp_servers(
        self, requested: list[str]
    ) -> tuple[list[str] | None, dict[str, str] | None]:
        """Return the server_id of each requested MCP server, and the lookup used.

        Both are None when no server is requested: the servers are only listed
        when some are, so a key that cannot read them can still run the action
        without any. The lookup is passed on to `register_agent`, so the run
        lists the servers once.
        """
        if not requested:
            return None, None
        with litellm_errors("Could not list LiteLLM MCP servers", "Lookup failed"):
            lookup = await mcp_server_lookup(self.client)
        return resolve_requested_mcp_servers(requested, lookup), lookup

    async def register_agent(
        self,
        agent: LiteLLMAgentDetail,
        run: IntegrationRun,
        mcp_lookup: dict[str, str] | None = None,
    ) -> None:
        """Bring the agent's Port entity up to date before the next resync.

        The agent goes through the same shaping as the resync. A disabled agent
        that the mapping leaves out is deleted from Port, as the next resync
        would do. A failure here, including a key that cannot list MCP servers
        for the agent's relations, is logged and never fails the run: the
        change already happened in LiteLLM, and the next resync brings the
        catalog up to date.
        """
        shaped = public_agent(agent.model_dump(mode="json"))
        if shaped is None:
            return
        try:
            # register_raw and unregister_raw need an event type Port accepts
            # for entity changes; the action-run context has none.
            async with event_context(EventType.HTTP_REQUEST, trigger_type="machine"):
                if agent.enabled is False and not await _syncs_disabled_agents():
                    await ocean.unregister_raw(ObjectKind.AGENT, [shaped])
                    return
                if mcp_lookup is None and agent.mcp_servers:
                    mcp_lookup = await mcp_server_lookup(self.client)
                resolved = resolve_mcp_servers(shaped, mcp_lookup or {})
                if agent.litellm_params.get("skill_ids"):
                    # Same check as the resync, so an unknown id creates no
                    # empty skill entity.
                    resolved = resolve_skills(resolved, await skill_ids(self.client))
                await ocean.register_raw(ObjectKind.AGENT, [resolved])
        except (*CLIENT_ERRORS, BaseOceanException) as error:
            message = (
                "The agent changed in LiteLLM but could not be updated in Port "
                f"until the next resync: {error}"
            )
            logger.warning(message)
            await ocean.port_client.post_run_log(
                run, message, level="WARNING", should_raise=False
            )


async def _syncs_disabled_agents() -> bool:
    """Whether some agent resource of the mapping syncs disabled agents."""
    config: PortAppConfig = (
        await ocean.integration.port_app_config_handler.get_port_app_config()
    )
    return any(
        isinstance(resource, LitellmAgentResourceConfig)
        and resource.selector.include_disabled
        for resource in config.resources
    )
