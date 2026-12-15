from __future__ import annotations

import asyncio
import functools
import hashlib
import re
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from urllib.parse import urlsplit, urlunsplit
from anthropic import APIError, APIStatusError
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
_REMINT_ATTEMPTS = 3
# Older than any run access token they hold, so no live session can still be using them.
_STALE_QUERY_CREDENTIAL_AGE = timedelta(days=1)
_PORT_MCP_SERVER_NAME_PATTERN = re.compile(
    rf"^{PORT_MCP_SERVER_NAME}(-[0-9a-f]{{8}})?$"
)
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
    # Claude matches vault credentials by exact MCP URL — keep host and query as-is.
    if _port_mcp_relative_path(url) is None:
        # Customer servers may treat `/mcp` and `/mcp/` differently; keep their URL as given.
        return url.rstrip("/")
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=parts.path.rstrip("/"), fragment=""))


def _canonical_location(url: str) -> tuple[str, str] | None:
    """(origin, path) identifying the endpoint, or None if the URL can't be parsed.

    The query doesn't change which endpoint it is.
    """
    try:
        parts = urlsplit(url)
        port = f":{parts.port}" if parts.port else ""
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if host.endswith(".getport.io"):
        host = f"{host.removesuffix('.getport.io')}.port.io"
    return f"{parts.scheme.lower()}://{host}{port}", parts.path.rstrip("/")


def _query_suffix(url: str) -> str:
    query = urlsplit(url).query
    if not query:
        return ""
    return f"-{hashlib.sha256(query.encode()).hexdigest()[:8]}"


def _port_mcp_relative_path(url: str) -> str | None:
    """Path after the configured Port MCP base, or None if ``url`` isn't under it."""
    try:
        base = _canonical_location(_required_port_mcp_url())
    except RuntimeError:
        return None
    candidate = _canonical_location(url)
    if base is None or candidate is None:
        return None
    base_origin, base_path = base
    origin, path = candidate
    if origin != base_origin:
        return None
    if path == base_path:
        return ""
    if path.startswith(f"{base_path}/"):
        return path[len(base_path) :]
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
        return f"{PORT_MCP_SERVER_NAME}{_query_suffix(url)}"
    if rel is not None and rel.startswith("/virtual-server/"):
        identifier = rel.removeprefix("/virtual-server/").split("/")[0]
        return f"port-virtual-mcp-{identifier}{_query_suffix(url)}"
    normalized = _normalize_port_mcp_url(url)
    digest = hashlib.sha256(normalized.encode()).hexdigest()[:8]
    return f"mcp-{digest}"


def _is_port_family_mcp_name(name: str) -> bool:
    return bool(_PORT_MCP_SERVER_NAME_PATTERN.match(name)) or name.startswith(
        "port-virtual-mcp-"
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
    rel = _port_mcp_relative_path(url)
    if rel == "":
        return f"{PORT_MCP_CREDENTIAL_NAME}{_query_suffix(url)}"
    path = rel if rel is not None else urlsplit(url).path
    identifier = path.rstrip("/").rsplit("/", maxsplit=1)[-1]
    return f"port-virtual-{identifier}{_query_suffix(url)}"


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
    """Per-session MCP list: drop Port-family bindings, keep customer MCP, add ``mcp_urls``."""
    target_urls = {_normalize_port_mcp_url(url) for url in mcp_urls}
    mcp_servers: list[BetaManagedAgentsURLMCPServerParams] = [
        _dump_mcp_server(server)
        for server in agent.mcp_servers or []
        if not _is_port_family_mcp_name(server.name)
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
        tools.append(_port_mcp_toolset(server_name))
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


def _is_stale_query_sibling(
    credential: BetaManagedAgentsCredential, url: str, now: datetime
) -> bool:
    """Same endpoint as ``url`` with a different query, not reminted recently."""
    auth = credential.auth
    if auth.type != "static_bearer":
        return False
    other = _normalize_port_mcp_url(auth.mcp_server_url)
    other_query = urlsplit(other).query
    return (
        bool(other_query)
        and other_query != urlsplit(url).query
        and _canonical_location(other) == _canonical_location(url)
        and now - credential.updated_at > _STALE_QUERY_CREDENTIAL_AGE
    )


async def _find_credential_and_delete_stale_siblings(
    client: AnthropicClient, vault_id: str, url: str
) -> BetaManagedAgentsCredential | None:
    """Match ``url`` exactly; delete old credentials for the same endpoint with other queries.

    Every distinct query (e.g. one per factory line) gets its own credential, since Claude
    matches credentials by exact URL, so without this they pile up in the vault.
    """
    now = datetime.now(UTC)
    match: BetaManagedAgentsCredential | None = None
    stale: list[BetaManagedAgentsCredential] = []
    async for page in client.paginate(
        client.beta.vaults.credentials.list(vault_id=vault_id)
    ):
        for credential in cast(list[BetaManagedAgentsCredential], page):
            if match is None and _is_vault_credential_url_matching(credential, url):
                match = credential
            elif _is_stale_query_sibling(credential, url, now):
                stale.append(credential)
    for credential in stale:
        try:
            await client.beta.vaults.credentials.delete(
                credential.id, vault_id=vault_id
            )
            logger.info(
                f"Deleted stale Port MCP credential '{credential.display_name}'"
            )
        except APIError as error:
            logger.warning(
                f"Failed to delete stale Port MCP credential {credential.id} "
                f"({type(error).__name__})"
            )
    return match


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
    credential_match: Any
    if urlsplit(url).query:
        credential_match = await _find_credential_and_delete_stale_siblings(
            client, vault_id, url
        )
    else:
        credential_match = await find_first_match_in_generator(
            client.paginate(client.beta.vaults.credentials.list(vault_id=vault_id)),
            functools.partial(_is_vault_credential_url_matching, url=url),
        )
    display_name = _credential_display_name(url)
    if credential_match is None:
        logger.info(f"Creating Port MCP credential '{display_name}'")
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
        credential = cast(BetaManagedAgentsCredential, credential_match)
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
