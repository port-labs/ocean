from __future__ import annotations

import asyncio
import functools
import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from anthropic import APIStatusError, NotFoundError
from anthropic.types.beta import (
    BetaManagedAgentsAgent,
)
from anthropic.types.beta.beta_managed_agents_agent import Tool
from anthropic.types.beta.beta_managed_agents_agent_with_overrides_params import (
    BetaManagedAgentsAgentWithOverridesParams,
    Tool as OverrideToolParams,
)
from anthropic.types.beta.beta_managed_agents_mcp_toolset_params import (
    BetaManagedAgentsMCPToolsetParams,
)
from anthropic.types.beta.beta_managed_agents_url_mcp_server_params import (
    BetaManagedAgentsURLMCPServerParams,
)
from anthropic.types.beta.beta_managed_agents_vault import BetaManagedAgentsVault
from anthropic.types.beta.vaults.beta_managed_agents_credential import (
    BetaManagedAgentsCredential,
)
from anthropic.types.beta.beta_managed_agents_mcp_server_url_definition import (
    BetaManagedAgentsMCPServerURLDefinition,
)
from loguru import logger
from pydantic import BaseModel
from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.utils import get_run_access_token
from port_ocean.utils.async_iterators import find_first_match_in_generator
from claude_managed_agents.clients.anthropic_client import AnthropicClient
from port_ocean.core.models import WorkflowNodeRun

PORT_MCP_SERVER_NAME = "port"
PORT_MCP_CREDENTIAL_NAME = "port-mcp"
VIRTUAL_MCP_SERVER_NAME_PREFIX = "port-virtual-mcp-"
# The longest credential display name Claude accepts.
CREDENTIAL_DISPLAY_NAME_MAX_LENGTH = 255
# The most credentials Claude keeps in one vault.
VAULT_CREDENTIALS_LIMIT = 20
# Pruned to below the limit, so replicas that add at the same time don't overflow the vault.
VAULT_CREDENTIALS_CAP = 18
# The longest factory stage timeout, so no factory session still uses a credential unused for longer.
VIRTUAL_MCP_CREDENTIAL_MAX_IDLE = timedelta(days=7)
_REMINT_ATTEMPTS = 3
_vault_locks: dict[str, asyncio.Lock] = {}
_vault_locks_guard = asyncio.Lock()


async def lock_for_vault(vault_key: str) -> asyncio.Lock:
    async with _vault_locks_guard:
        return _vault_locks.setdefault(vault_key, asyncio.Lock())


class PortMcpBinding(BaseModel):
    mcp_server_url: str
    vault_id: str
    credential_id: str


def _normalize_port_mcp_url(url: str) -> str:
    # Claude matches vault credentials by exact MCP URL — keep host as-is.
    return url.rstrip("/")


def _canonical_url(url: str) -> str:
    return _normalize_port_mcp_url(url).replace(".getport.io/", ".port.io/", 1)


def _port_mcp_relative_path(url: str) -> str | None:
    """Path after the configured Port MCP base, or None if ``url`` isn't under it."""
    try:
        base = _canonical_url(_required_port_mcp_url())
    except RuntimeError:
        return None
    candidate = _canonical_url(url)
    if candidate == base:
        return ""
    prefix = f"{base}/"
    if candidate.startswith(prefix):
        return candidate[len(base) :]
    return None


def is_port_mcp_url(url: str) -> bool:
    """True when ``url`` is the configured Port MCP base or a path under it."""
    return _port_mcp_relative_path(url) is not None


def port_family_mcp_urls_on_agent(
    mcp_servers: list[BetaManagedAgentsMCPServerURLDefinition],
) -> list[str]:
    """Port MCP + virtual-server URLs on an agent or session agent snapshot."""
    urls: list[str] = []
    for server in mcp_servers:
        normalized = _normalize_port_mcp_url(server.url)
        if is_port_mcp_url(normalized):
            urls.append(normalized)
    return urls


def mcp_server_name_for_url(url: str) -> str:
    rel = _port_mcp_relative_path(url)
    if rel == "":
        return PORT_MCP_SERVER_NAME
    if rel is not None and rel.startswith("/virtual-server/"):
        identifier = rel.removeprefix("/virtual-server/").split("/")[0].split("?")[0]
        return f"{VIRTUAL_MCP_SERVER_NAME_PREFIX}{identifier}"
    normalized = _normalize_port_mcp_url(url)
    digest = hashlib.sha256(normalized.encode()).hexdigest()[:8]
    return f"mcp-{digest}"


def _is_port_family_mcp_name(name: str) -> bool:
    return name == PORT_MCP_SERVER_NAME or name.startswith(
        VIRTUAL_MCP_SERVER_NAME_PREFIX
    )


def _is_vault_name_matching(vault: BetaManagedAgentsVault, name: str) -> bool:
    return vault.display_name == name


def _is_vault_credential_url_matching(
    credential: BetaManagedAgentsCredential, url: str
) -> bool:
    auth = credential.auth
    if auth.type != "static_bearer":
        return False
    return _normalize_port_mcp_url(auth.mcp_server_url) == _normalize_port_mcp_url(url)


def _required_port_mcp_url() -> str:
    port_mcp_url = ocean.config.port.mcp_url
    if not port_mcp_url:
        raise RuntimeError("Port MCP URL is not configured for this integration")
    return port_mcp_url


def port_mcp_base_url() -> str:
    return _normalize_port_mcp_url(_required_port_mcp_url())


def _port_mcp_toolset(port_mcp_server_name: str) -> BetaManagedAgentsMCPToolsetParams:
    return {
        "type": "mcp_toolset",
        "mcp_server_name": port_mcp_server_name,
        "default_config": {
            "enabled": True,
            "permission_policy": {"type": "always_allow"},
        },
    }


def _declared_port_toolsets(
    agent: BetaManagedAgentsAgent,
) -> dict[str, dict[str, Any]]:
    """The agent's own toolsets for Port-family servers, by canonical URL.

    An agent can declare Port MCP under any name, and on either of its hosts.
    """
    url_by_name = {
        server.name: _canonical_url(server.url)
        for server in agent.mcp_servers or []
        if is_port_mcp_url(server.url)
    }
    return {
        url_by_name[name]: cast(dict[str, Any], _dump_tool(tool))
        for tool in agent.tools or []
        if (name := _tool_mcp_server_name(tool)) in url_by_name and name is not None
    }


def _session_mcp_toolset(
    server_name: str, declared: dict[str, Any] | None
) -> BetaManagedAgentsMCPToolsetParams:
    """Every tool, or only the ones the agent's own toolset enables.

    Enabled tools are always allowed, since nobody is there to confirm a call.
    """
    toolset = _port_mcp_toolset(server_name)
    if declared is None:
        return toolset
    enabled_by_default = (declared.get("default_config") or {}).get("enabled")
    if enabled_by_default is None:
        enabled_by_default = True
    toolset["default_config"] = {
        "enabled": enabled_by_default,
        "permission_policy": {"type": "always_allow"},
    }
    toolset["configs"] = [
        {
            "name": config["name"],
            "enabled": (
                enabled_by_default
                if config.get("enabled") is None
                else config["enabled"]
            ),
            "permission_policy": {"type": "always_allow"},
        }
        for config in declared.get("configs") or []
    ]
    return toolset


def _tool_mcp_server_name(tool: Tool | dict[str, Any]) -> str | None:
    if isinstance(tool, dict):
        if tool.get("type") != "mcp_toolset":
            return None
        name = tool.get("mcp_server_name")
        return name if isinstance(name, str) else None
    if tool.type != "mcp_toolset":
        return None
    return tool.mcp_server_name


def _credential_display_name(url: str) -> str:
    """The query, which can hold a line and many skills, is replaced by a hash of the URL."""
    normalized = _normalize_port_mcp_url(url)
    if normalized == port_mcp_base_url():
        return PORT_MCP_CREDENTIAL_NAME
    path, has_query, _ = normalized.partition("?")
    name = f"port-virtual-{path.rsplit('/', maxsplit=1)[-1]}"
    if has_query:
        name = f"{name}-{hashlib.sha256(normalized.encode()).hexdigest()[:8]}"
    return name[:CREDENTIAL_DISPLAY_NAME_MAX_LENGTH]


def _dump_mcp_server(
    server: BetaManagedAgentsMCPServerURLDefinition,
) -> BetaManagedAgentsURLMCPServerParams:
    return {"type": server.type, "name": server.name, "url": server.url}


def _dump_tool(tool: Tool | dict[str, Any]) -> OverrideToolParams:
    if isinstance(tool, dict):
        return cast(OverrideToolParams, dict(tool))
    if hasattr(tool, "model_dump"):
        return cast(OverrideToolParams, tool.model_dump(mode="json", exclude_none=True))
    raise TypeError(f"unsupported tool type: {type(tool)!r}")


def build_session_agent_overrides(
    agent: BetaManagedAgentsAgent,
    mcp_urls: list[str],
) -> BetaManagedAgentsAgentWithOverridesParams:
    """Per-session MCP list: drop Port-family bindings, keep customer MCP, add ``mcp_urls``.

    A Port-family server that the agent declares too keeps the agent's tool allowlist.
    """
    declared_toolsets = _declared_port_toolsets(agent)
    target_urls = {_normalize_port_mcp_url(url) for url in mcp_urls}
    mcp_servers: list[BetaManagedAgentsURLMCPServerParams] = [
        _dump_mcp_server(server)
        for server in agent.mcp_servers or []
        if not _is_port_family_mcp_name(server.name)
        and not is_port_mcp_url(server.url)
        and _normalize_port_mcp_url(server.url) not in target_urls
    ]
    kept_names = {server["name"] for server in mcp_servers}
    for url in mcp_urls:
        normalized = _normalize_port_mcp_url(url)
        server_name = mcp_server_name_for_url(normalized)
        mcp_servers.append({"type": "url", "name": server_name, "url": normalized})
    tools: list[OverrideToolParams] = [
        _dump_tool(tool)
        for tool in agent.tools or []
        if (mcp_name := _tool_mcp_server_name(tool)) is None or mcp_name in kept_names
    ]
    for url in mcp_urls:
        normalized = _normalize_port_mcp_url(url)
        server_name = mcp_server_name_for_url(normalized)
        tools.append(
            _session_mcp_toolset(
                server_name, declared_toolsets.get(_canonical_url(url))
            )
        )
    return {
        "type": "agent_with_overrides",
        "id": agent.id,
        "version": agent.version,
        "mcp_servers": mcp_servers,
        "tools": tools,
    }


async def get_or_create_mcp_vault(
    client: AnthropicClient, vault_name: str
) -> BetaManagedAgentsVault:
    vault_match = cast(
        BetaManagedAgentsVault | None,
        await find_first_match_in_generator(
            client.paginate(client.beta.vaults.list()),
            functools.partial(_is_vault_name_matching, name=vault_name),
        ),
    )
    if vault_match is None:
        logger.info(f"Creating Port MCP vault '{vault_name}'")
        return await client.beta.vaults.create(display_name=vault_name)

    return vault_match


async def ensure_port_mcp_credential(
    client: AnthropicClient,
    run: WorkflowNodeRun,
    vault_id: str,
    mcp_server_url: str,
) -> PortMcpBinding:
    """Create or remint the vault credential for one MCP URL."""
    access_token = get_run_access_token(run)
    if access_token is None:
        raise RuntimeError(
            "portAccessToken is required to mint Port-family MCP vault credentials"
        )

    url = _normalize_port_mcp_url(mcp_server_url)
    credentials = [
        cast(BetaManagedAgentsCredential, credential)
        async for page in client.paginate(
            client.beta.vaults.credentials.list(vault_id=vault_id)
        )
        for credential in page
    ]
    credential_match = next(
        (c for c in credentials if _is_vault_credential_url_matching(c, url)), None
    )
    display_name = _credential_display_name(url)
    if credential_match is None:
        await prune_virtual_mcp_credentials(client, vault_id, credentials)
        logger.info(f"Creating Port MCP credential '{display_name}' for {url}")
        raw_credential: Any = await client.beta.vaults.credentials.create(
            vault_id,
            auth={
                "type": "static_bearer",
                "token": access_token,
                "mcp_server_url": url,
            },
            display_name=display_name,
        )
        credential = cast(BetaManagedAgentsCredential, raw_credential)
    else:
        credential = credential_match
        binding = PortMcpBinding(
            mcp_server_url=url,
            vault_id=vault_id,
            credential_id=credential.id,
        )
        await remint_port_mcp_credential(client, run, binding)
    return PortMcpBinding(
        mcp_server_url=url,
        vault_id=vault_id,
        credential_id=credential.id,
    )


def _is_virtual_mcp_credential(credential: BetaManagedAgentsCredential) -> bool:
    auth = credential.auth
    return auth.type == "static_bearer" and mcp_server_name_for_url(
        auth.mcp_server_url
    ).startswith(VIRTUAL_MCP_SERVER_NAME_PREFIX)


async def prune_virtual_mcp_credentials(
    client: AnthropicClient,
    vault_id: str,
    credentials: list[BetaManagedAgentsCredential],
) -> None:
    """Before the vault gains a credential: delete virtual MCP credentials unused for
    VIRTUAL_MCP_CREDENTIAL_MAX_IDLE, then the least recently used while the vault is full.
    Every run remints its credentials, so ``updated_at`` is when one was last used.
    """
    now = datetime.now(UTC)
    active = [c for c in credentials if c.archived_at is None]
    virtual = sorted(
        (c for c in active if _is_virtual_mcp_credential(c)),
        key=lambda c: c.updated_at,
    )
    stale = [c for c in virtual if now - c.updated_at > VIRTUAL_MCP_CREDENTIAL_MAX_IDLE]
    over_cap = max(0, len(active) - len(stale) + 1 - VAULT_CREDENTIALS_CAP)
    evicted = virtual[len(stale) :][:over_cap]
    if len(active) - len(stale) - len(evicted) >= VAULT_CREDENTIALS_LIMIT:
        raise RuntimeError(
            f"Vault {vault_id} holds {VAULT_CREDENTIALS_LIMIT} credentials, the most it "
            "can, and has no Port virtual MCP credential left to delete"
        )
    for credential in evicted:
        logger.warning(
            f"Vault {vault_id} is nearly full; deleting {credential.id}, last used "
            f"{now - credential.updated_at} ago. A session still using it loses that "
            "MCP server"
        )
    for credential in stale + evicted:
        try:
            await client.beta.vaults.credentials.delete(
                credential.id, vault_id=vault_id
            )
        except NotFoundError:
            continue
        logger.info(
            f"Deleted virtual MCP credential {credential.id} from vault {vault_id}"
        )


def port_mcp_binding_cache_key(vault_name: str, mcp_server_url: str) -> str:
    # Vault name scopes the cache per user vault; the same MCP URL is stored on many vaults.
    return f"{vault_name}:{mcp_server_url}"


async def remint_port_mcp_credential(
    client: AnthropicClient, run: WorkflowNodeRun, binding: PortMcpBinding
) -> None:
    """Refresh the vault bearer token from the workflow run's portAccessToken."""
    access_token = get_run_access_token(run)
    if access_token is None:
        raise RuntimeError(
            "portAccessToken is required to remint Port-family MCP vault credentials"
        )
    for attempt in range(1, _REMINT_ATTEMPTS + 1):
        try:
            await client.beta.vaults.credentials.update(
                binding.credential_id,
                vault_id=binding.vault_id,
                auth={
                    "type": "static_bearer",
                    "token": access_token,
                },
            )
            return
        except APIStatusError as error:
            if error.status_code != 409 or attempt == _REMINT_ATTEMPTS:
                raise
            logger.warning(
                f"Concurrent remint of vault credential {binding.credential_id} "
                f"(409); retry {attempt}/{_REMINT_ATTEMPTS}"
            )
