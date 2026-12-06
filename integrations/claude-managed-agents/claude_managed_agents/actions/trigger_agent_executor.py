from dataclasses import dataclass
from typing import Any, Self

from anthropic import APIStatusError
from anthropic.types.beta import BetaManagedAgentsAgent
from anthropic.types.beta.beta_managed_agents_session import BetaManagedAgentsSession
from anthropic.types.beta.sessions.beta_managed_agents_user_message_event import (
    BetaManagedAgentsUserMessageEvent,
)
from anthropic.types.beta.sessions.beta_managed_agents_session_requires_action import (
    BetaManagedAgentsSessionRequiresAction,
)
from anthropic.types.beta.sessions.beta_managed_agents_session_status_idle_event import (
    BetaManagedAgentsSessionStatusIdleEvent,
)
from loguru import logger
from port_ocean.context.ocean import ocean
from port_ocean.core.models import (
    IntegrationRun,
    ResolvedExecutionIdentity,
    WorkflowNodeRun,
)
from port_ocean.exceptions.execution_manager import ActionExecutionError
from pydantic import ConfigDict, Field, field_validator, model_validator
from port_ocean.utils.ttl_cache import TTLCache
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from claude_managed_agents.actions.abstract_executor import AbstractAnthropicExecutor
from claude_managed_agents.actions.port_mcp_utils import (
    PortMcpBinding,
    attach_port_mcp_settings_to_agent_config,
    build_session_agent_overrides,
    ensure_port_mcp_credential,
    get_or_create_mcp_vault,
    is_port_mcp_url,
    lock_for_vault,
    port_family_mcp_urls_on_agent,
    port_mcp_binding_cache_key,
    remint_port_mcp_credential,
    _normalize_port_mcp_url,
)
from claude_managed_agents.actions.prompt_images import (
    load_prompt_images,
    prompt_without_images,
)
from claude_managed_agents.actions.types import TriggerAgentSessionOutput
from claude_managed_agents.actions.utils import (
    build_external_id,
    build_session_link,
    normalize_session_config,
)
from claude_managed_agents.integration import ObjectKind
from claude_managed_agents.stream_manager import get_stream_manager
from claude_managed_agents.webhook_processors.registry import WEBHOOK_PATH
from claude_managed_agents.webhook_processors.trigger_agent_webhook_processor import (
    TriggerAgentWebhookProcessor,
)
from urllib.parse import urlparse

STARTING_STATUS_LABEL = "Sending prompt"
SESSION_RUNNING_STATUS_LABEL = "Session running"
PROMPT_SENT_STATUS_LABEL = "Prompt sent"
SESSION_NOT_CONTINUABLE_STATUS_LABEL = "Cannot continue"
SESSION_START_FAILED_STATUS_LABEL = "Start failed"
PORT_IDENTITY_ID_KEY = "port_identity_id"
MANAGED_MCP_REQUIRES_IDENTITY = (
    "Port MCP URLs in mcpServers require executionIdentity on the workflow node"
)

# Claude refuses an image by its size or dimensions with a 400, and a request that is too large with a 413.
IMAGES_REJECTED_STATUS = (400, 413)
MAX_LISTED_IMAGES = 10
_CACHE_TTL_SECONDS = 120
_CACHE_MAX_ITEMS = 100


class TriggerAgentInputs(AbstractActionInput):
    model_config = ConfigDict(strict=True)

    agentId: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    sessionId: str | None = None
    environmentId: str = ""
    vaultName: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    enablePortMcp: bool = True
    mcpServers: list[str] | None = None
    reportSessionStatus: bool = False
    gitAccessToken: str | None = Field(default=None, min_length=1)

    @field_validator("mcpServers", mode="before")
    @classmethod
    def normalize_mcp_servers(cls, value: object) -> list[str] | None:
        if value is None:
            return None
        if not isinstance(value, list):
            raise ValueError("mcpServers must be a list")
        seen: set[str] = set()
        normalized: list[str] = []
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise ValueError("each mcpServers entry must be a non-empty URL string")
            parsed = urlparse(item.strip())
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                raise ValueError(f"invalid MCP server URL: {item!r}")
            url = _normalize_port_mcp_url(item.strip())
            if url not in seen:
                seen.add(url)
                normalized.append(url)
        return normalized

    @model_validator(mode="after")
    def require_environment_for_new_session(self) -> Self:
        if not self.sessionId and not self.environmentId:
            raise ValueError("environmentId is required when starting a new session")
        return self


@dataclass(frozen=True)
class PortMcpWorkflowContext:
    workflow_run: WorkflowNodeRun
    execution_identity: ResolvedExecutionIdentity
    vault_name: str | None
    enable_port_mcp: bool


def port_mcp_workflow_context(
    inputs: TriggerAgentInputs,
    run: IntegrationRun,
    agent: BetaManagedAgentsAgent | None = None,
) -> PortMcpWorkflowContext | None:
    """Return vault context when this run should ensure and/or remint Port-family MCPs."""
    if not isinstance(run, WorkflowNodeRun) or run.execution_identity is None:
        return None
    identity = run.execution_identity
    if inputs.mcpServers is not None:
        port_urls = [u for u in inputs.mcpServers if is_port_mcp_url(u)]
        if not port_urls:
            return None
        return PortMcpWorkflowContext(run, identity, inputs.vaultName, False)
    has_input = inputs.enablePortMcp
    has_existing = bool(
        agent is not None and port_family_mcp_urls_on_agent(agent.mcp_servers or [])
    )
    if not has_input and not has_existing:
        return None
    return PortMcpWorkflowContext(run, identity, inputs.vaultName, inputs.enablePortMcp)


def session_config_with_port_mcp(
    api_config: dict[str, Any],
    vault_id: str,
    execution_identity: ResolvedExecutionIdentity,
) -> dict[str, Any]:
    vault_ids = list(api_config.get("vault_ids") or [])
    if vault_id not in vault_ids:
        vault_ids.append(vault_id)
    return {
        **api_config,
        "metadata": {
            **(api_config.get("metadata") or {}),
            PORT_IDENTITY_ID_KEY: execution_identity.identifier,
        },
        "vault_ids": vault_ids,
    }


class TriggerAgentExecutor(AbstractAnthropicExecutor):
    """Executor for the `trigger_agent` action.

    Starts a new session or continues an idle session, sends a user message, and
    marks the run as started with an external ID derived from the session and the
    sent message event. Completion is reported asynchronously by
    `TriggerAgentWebhookProcessor` when the session reaches a terminal state.

    New sessions have no partition key and may execute in parallel, since each
    creates an independent session; continuations are serialized per session id
    to avoid two runs racing on the same session.
    """

    ACTION_NAME = "trigger_agent"
    WEBHOOK_PROCESSOR_CLASS = TriggerAgentWebhookProcessor
    WEBHOOK_PATH = WEBHOOK_PATH

    _agent_cache = TTLCache[BetaManagedAgentsAgent](
        ttl_seconds=_CACHE_TTL_SECONDS, max_items=_CACHE_MAX_ITEMS
    )
    _port_mcp_cache = TTLCache[PortMcpBinding](
        ttl_seconds=_CACHE_TTL_SECONDS, max_items=_CACHE_MAX_ITEMS
    )

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        session_id = run.execution_properties.get("sessionId")
        if session_id:
            return session_id
        return None

    async def _ensure_port_mcp_vault_ready(
        self,
        port_mcp: PortMcpWorkflowContext,
        mcp_urls: list[str],
    ) -> str:
        vault_name = port_mcp.vault_name or port_mcp.execution_identity.identifier
        async with await lock_for_vault(vault_name):
            vault_id: str | None = None
            urls_to_resolve: set[str] = set(mcp_urls)

            for url in mcp_urls:
                cached = self._port_mcp_cache.get(
                    port_mcp_binding_cache_key(vault_name, url)
                )
                if cached is None:
                    continue
                vault_id = vault_id or cached.vault_id
                await remint_port_mcp_credential(
                    self.client, port_mcp.workflow_run, cached
                )
                urls_to_resolve.discard(url)

            if vault_id is None:
                vault_id = (await get_or_create_mcp_vault(self.client, vault_name)).id

            for url in urls_to_resolve:
                binding = await ensure_port_mcp_credential(
                    self.client,
                    port_mcp.workflow_run,
                    vault_id,
                    url,
                )
                self._port_mcp_cache.set(
                    port_mcp_binding_cache_key(vault_name, url), binding
                )

            return vault_id

    async def _ensure_session_continuable(
        self, session_id: str, run: IntegrationRun
    ) -> BetaManagedAgentsSession:
        session = await self.client.get_session(session_id)
        if session.status != "idle":
            raise ActionExecutionError(
                f"Session {session_id} cannot be continued "
                f"(status={session.status!r}); "
                "only idle sessions accept a new prompt",
                status_label=SESSION_NOT_CONTINUABLE_STATUS_LABEL,
            )

        async for batch in self.client.get_session_events(
            session_id,
            types=["session.status_idle"],
            order="desc",
            limit=1,
        ):
            idle_event = batch[0]
            if isinstance(idle_event, BetaManagedAgentsSessionStatusIdleEvent):
                stop_reason = idle_event.stop_reason
                if isinstance(stop_reason, BetaManagedAgentsSessionRequiresAction):
                    raise ActionExecutionError(
                        f"Session {session_id} is waiting for user action "
                        "(tool confirmation or similar) and cannot accept a plain prompt",
                        status_label=SESSION_NOT_CONTINUABLE_STATUS_LABEL,
                    )
            break

        owner = (session.metadata or {}).get(PORT_IDENTITY_ID_KEY)
        if owner:
            identity = (
                run.execution_identity if isinstance(run, WorkflowNodeRun) else None
            )
            if identity is None:
                raise ActionExecutionError(
                    f"Cannot continue session {session.id}: owned by {owner} "
                    "without an execution identity",
                )
            if owner != identity.identifier:
                raise ActionExecutionError(
                    f"Cannot continue session {session.id}: owned by {owner}, "
                    f"run is {identity.identifier}",
                )

        return session

    async def _ensure_agent_port_mcp_configured(
        self, agent: BetaManagedAgentsAgent, port_mcp: PortMcpWorkflowContext
    ) -> BetaManagedAgentsAgent:
        payload, changed = attach_port_mcp_settings_to_agent_config(
            {},
            existing_agent=agent,
            enable_port_mcp=port_mcp.enable_port_mcp,
        )
        if not changed:
            return agent
        updated = await self.client.update_agent(
            agent.id,
            version=agent.version,
            payload=payload,
        )
        self._agent_cache.set(agent.id, updated)
        return updated

    async def _create_new_trigger_session(
        self,
        inputs: TriggerAgentInputs,
        session_agent: str | dict[str, Any],
        port_mcp: PortMcpWorkflowContext | None,
        port_mcp_urls: list[str],
    ) -> BetaManagedAgentsSession:
        api_config = await normalize_session_config(
            inputs.config,
            mount_token=inputs.gitAccessToken,
        )
        if port_mcp is not None:
            vault_id = await self._ensure_port_mcp_vault_ready(port_mcp, port_mcp_urls)
            api_config = session_config_with_port_mcp(
                api_config, vault_id, port_mcp.execution_identity
            )
        session = await self.client.create_session(
            session_agent,
            inputs.environmentId,
            extra=api_config or None,
        )
        if not session.id:
            raise ActionExecutionError(
                "Session was created but no session id was returned",
                status_label=SESSION_START_FAILED_STATUS_LABEL,
            )
        return session

    def _assert_port_mcp_identity(
        self, inputs: TriggerAgentInputs, run: IntegrationRun
    ) -> None:
        if inputs.mcpServers is None:
            return
        port_urls = [u for u in inputs.mcpServers if is_port_mcp_url(u)]
        if not port_urls:
            return
        if not isinstance(run, WorkflowNodeRun) or run.execution_identity is None:
            raise ActionExecutionError(
                MANAGED_MCP_REQUIRES_IDENTITY,
                status_label=SESSION_START_FAILED_STATUS_LABEL,
            )

    async def _send_prompt(
        self, session_id: str, prompt: str, run: IntegrationRun
    ) -> BetaManagedAgentsUserMessageEvent:
        """Sends the prompt with the Port images it links to. Images never fail the run.

        An image that can't be loaded is labeled "not attached" in the prompt and logged on the run. If Claude rejects
        the images themselves (a size or dimension it does not take), the prompt goes without any of them.
        """
        images = await load_prompt_images(prompt)
        if images.failed:
            await self._warn(
                run,
                f"Could not attach {len(images.failed)} image(s) linked in the prompt: "
                + ", ".join(images.failed[:MAX_LISTED_IMAGES])
                + (", ..." if len(images.failed) > MAX_LISTED_IMAGES else ""),
            )
        try:
            return await self.client.send_user_message(
                session_id, images.prompt, images.blocks
            )
        except APIStatusError as error:
            if not images.blocks or error.status_code not in IMAGES_REJECTED_STATUS:
                raise
            await self._warn(
                run,
                f"Claude rejected the images ({error.status_code}); sent the prompt without them",
            )
            return await self.client.send_user_message(
                session_id, prompt_without_images(prompt)
            )

    @staticmethod
    async def _warn(run: IntegrationRun, message: str) -> None:
        logger.warning(f"{message} (run {run.id})")
        await ocean.port_client.post_run_log(
            run, message, level="WARNING", should_raise=False
        )

    async def execute(self, run: IntegrationRun) -> None:
        inputs = TriggerAgentInputs.from_execution_properties(run.execution_properties)
        self._assert_port_mcp_identity(inputs, run)

        await ocean.port_client.post_run_log(
            run,
            (
                f"Sending prompt to Claude agent {inputs.agentId} "
                f"(session {inputs.sessionId})"
                if inputs.sessionId
                else f"Starting a new session for Claude agent {inputs.agentId}"
            ),
            status_label=STARTING_STATUS_LABEL,
            should_raise=False,
        )

        agent = await self._agent_cache.get_or_fetch(
            inputs.agentId, lambda: self.client.get_agent(inputs.agentId)
        )

        use_session_overrides = inputs.mcpServers is not None
        mcp_servers = inputs.mcpServers

        if use_session_overrides:
            assert mcp_servers is not None
            if inputs.enablePortMcp:
                await self._warn(
                    run,
                    "enablePortMcp is ignored when mcpServers is set; session overrides define MCP servers",
                )
            port_mcp = port_mcp_workflow_context(inputs, run, agent)
            port_urls = [u for u in mcp_servers if is_port_mcp_url(u)]
            if inputs.sessionId:
                session = await self._ensure_session_continuable(inputs.sessionId, run)
                session_urls = port_family_mcp_urls_on_agent(
                    session.agent.mcp_servers or []
                )
                if session_urls and port_mcp is not None:
                    await self._ensure_port_mcp_vault_ready(port_mcp, session_urls)
            else:
                session_agent = build_session_agent_overrides(agent, mcp_servers)
                session = await self._create_new_trigger_session(
                    inputs,
                    session_agent,
                    port_mcp,
                    port_urls,
                )
        else:
            port_mcp = port_mcp_workflow_context(inputs, run, agent)
            if port_mcp is not None:
                agent = await self._ensure_agent_port_mcp_configured(agent, port_mcp)

            if inputs.sessionId:
                session = await self._ensure_session_continuable(inputs.sessionId, run)
                if port_mcp is not None:
                    await self._ensure_port_mcp_vault_ready(
                        port_mcp,
                        port_family_mcp_urls_on_agent(agent.mcp_servers or []),
                    )
            else:
                session = await self._create_new_trigger_session(
                    inputs,
                    inputs.agentId,
                    port_mcp,
                    (
                        port_family_mcp_urls_on_agent(agent.mcp_servers or [])
                        if port_mcp
                        else []
                    ),
                )

        user_message = await self._send_prompt(session.id, inputs.prompt, run)
        logger.info(
            f"Triggered Claude agent {inputs.agentId} via session {session.id} "
            f"(message {user_message.id}) for run {run.id}"
        )

        # Reflect the session in the catalog (no-op if the `session` kind is
        # not mapped). Status updates arrive later via webhooks. Best-effort:
        # never fails the run. Convert to dict only at the catalog boundary.
        await self.register_entity(
            ObjectKind.SESSION, session.to_dict(mode="json", warnings=False), run
        )

        external_id = build_external_id(session.id, user_message.id)
        session_url = build_session_link(
            self.client.get_console_host(),
            self.client.get_workspace_id(),
            session.id,
        )
        await ocean.port_client.update_run_started(
            run,
            session_url,
            external_id,
            extra_output=TriggerAgentSessionOutput(
                session_id=session.id,
                user_message_event_id=user_message.id,
                url=session_url,
            ).model_dump(),
            status_label=SESSION_RUNNING_STATUS_LABEL,
        )

        if inputs.reportSessionStatus:
            try:
                await self.client.update_session(
                    session.id,
                    metadata={"portExternalRunId": external_id},
                )
                await get_stream_manager().track(session.id, run)
            except Exception as exc:
                logger.warning(
                    f"Failed to store portExternalRunId on session "
                    f"{session.id}: {exc!r}"
                )
            return

        await ocean.port_client.report_run_completed(
            run,
            True,
            f"Prompt sent to session {session.id}",
            status_label=PROMPT_SENT_STATUS_LABEL,
        )
