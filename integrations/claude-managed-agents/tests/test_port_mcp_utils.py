from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Any, cast
from collections.abc import AsyncIterator, Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from anthropic import APIStatusError, NotFoundError
from anthropic.types.beta.vaults.beta_managed_agents_credential import (
    BetaManagedAgentsCredential,
)
from anthropic.types.beta.vaults.beta_managed_agents_static_bearer_auth_response import (
    BetaManagedAgentsStaticBearerAuthResponse,
)
import httpx

from claude_managed_agents.actions.port_mcp_utils import (
    PORT_MCP_SERVER_NAME,
    PortMcpBinding,
    VAULT_CREDENTIALS_CAP,
    VAULT_CREDENTIALS_LIMIT,
    _is_vault_credential_url_matching,
    build_session_agent_overrides,
    ensure_port_mcp_credential,
    get_or_create_mcp_vault,
    is_port_mcp_url,
    mcp_server_name_for_url,
    port_mcp_base_url,
    prune_virtual_mcp_credentials,
    remint_port_mcp_credential,
)


from tests.action_test_helpers import (
    empty_vault_pages,
    mock_ocean_with_client_secret,
    workflow_run_with_port_mcp,
)
from datetime import UTC, datetime, timedelta


def _overrides(agent: Any, mcp_urls: list[str]) -> dict[str, Any]:
    return cast(dict[str, Any], build_session_agent_overrides(agent, mcp_urls))


def test_is_port_mcp_url_under_configured_base_with_getport_alias() -> None:
    assert is_port_mcp_url("https://mcp.port.io/v1")
    assert is_port_mcp_url("https://mcp.getport.io/v1/virtual-server/x")
    assert not is_port_mcp_url("https://mcp.us.port.io/v1")
    assert not is_port_mcp_url("https://mcp.getport.io/v10")
    assert not is_port_mcp_url("https://example.com/mcp")
    assert not is_port_mcp_url("https://notport.io.evil.com/v1")


def test_is_port_mcp_url_matches_configured_base_for_local_dev() -> None:
    local = "https://inutilely-echolalic-remy.ngrok-free.dev/v1"
    with patch(
        "claude_managed_agents.actions.port_mcp_utils.ocean",
        SimpleNamespace(config=SimpleNamespace(port=SimpleNamespace(mcp_url=local))),
    ):
        assert is_port_mcp_url(f"{local}/virtual-server/_factory_executer")
        assert not is_port_mcp_url("https://other.ngrok-free.dev/v1")


def test_mcp_server_name_for_url_matches_base_with_getport_alias() -> None:
    factory = "https://mcp.port.io/v1/virtual-server/_factory_executer"
    with patch(
        "claude_managed_agents.actions.port_mcp_utils.ocean",
        SimpleNamespace(
            config=SimpleNamespace(
                port=SimpleNamespace(mcp_url="https://mcp.getport.io/v1")
            )
        ),
    ):
        assert (
            mcp_server_name_for_url("https://mcp.getport.io/v1") == PORT_MCP_SERVER_NAME
        )
        assert mcp_server_name_for_url(factory) == "port-virtual-mcp-_factory_executer"


def test_vault_credential_urls_keep_getport_and_port_hosts_distinct() -> None:
    from datetime import datetime

    from anthropic.types.beta.vaults.beta_managed_agents_credential import (
        BetaManagedAgentsCredential,
    )
    from anthropic.types.beta.vaults.beta_managed_agents_static_bearer_auth_response import (
        BetaManagedAgentsStaticBearerAuthResponse,
    )

    getport = "https://mcp.getport.io/v1"
    port = "https://mcp.port.io/v1"
    credential = BetaManagedAgentsCredential(
        id="cred_1",
        display_name="port-mcp",
        type="vault_credential",
        vault_id="vault_1",
        metadata={},
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        updated_at=datetime(2026, 1, 1, tzinfo=UTC),
        auth=BetaManagedAgentsStaticBearerAuthResponse(
            type="static_bearer",
            mcp_server_url=getport,
        ),
    )

    assert _is_vault_credential_url_matching(credential, getport)
    assert not _is_vault_credential_url_matching(credential, port)


def test_build_session_agent_overrides_adds_port_mcp_to_agent_without_mcp() -> None:
    agent = MagicMock()
    agent.id = "agent_1"
    agent.version = 1
    agent.mcp_servers = []
    agent.tools = []

    overrides = build_session_agent_overrides(agent, [port_mcp_base_url()])

    assert overrides["mcp_servers"] == [
        {
            "type": "url",
            "name": PORT_MCP_SERVER_NAME,
            "url": "https://mcp.getport.io/v1",
        }
    ]
    assert overrides["tools"] == [
        {
            "type": "mcp_toolset",
            "mcp_server_name": PORT_MCP_SERVER_NAME,
            "default_config": {
                "enabled": True,
                "permission_policy": {"type": "always_allow"},
            },
        }
    ]


def test_build_session_agent_overrides_replaces_stale_port_named_server() -> None:
    from anthropic.types.beta.beta_managed_agents_always_allow_policy import (
        BetaManagedAgentsAlwaysAllowPolicy,
    )
    from anthropic.types.beta.beta_managed_agents_mcp_server_url_definition import (
        BetaManagedAgentsMCPServerURLDefinition,
    )
    from anthropic.types.beta.beta_managed_agents_mcp_toolset import (
        BetaManagedAgentsMCPToolset,
    )
    from anthropic.types.beta.beta_managed_agents_mcp_toolset_default_config import (
        BetaManagedAgentsMCPToolsetDefaultConfig,
    )

    stale = BetaManagedAgentsMCPServerURLDefinition(
        type="url",
        name=PORT_MCP_SERVER_NAME,
        url="https://mcp.old-region.example/v1",
    )
    stale_toolset = BetaManagedAgentsMCPToolset(
        type="mcp_toolset",
        mcp_server_name=PORT_MCP_SERVER_NAME,
        configs=[],
        default_config=BetaManagedAgentsMCPToolsetDefaultConfig(
            enabled=False,
            permission_policy=BetaManagedAgentsAlwaysAllowPolicy(type="always_allow"),
        ),
    )
    agent = MagicMock()
    agent.id = "agent_1"
    agent.version = 1
    agent.mcp_servers = [stale]
    agent.tools = [stale_toolset]

    result = _overrides(agent, [port_mcp_base_url()])

    assert len(result["mcp_servers"]) == 1
    assert result["mcp_servers"][0]["url"] == "https://mcp.getport.io/v1"
    assert len(result["tools"]) == 1
    assert result["tools"][0]["mcp_server_name"] == PORT_MCP_SERVER_NAME
    assert result["tools"][0]["default_config"]["enabled"] is True


@pytest.mark.asyncio
async def test_ensure_port_mcp_binding_creates_vault_and_credential() -> None:
    client = MagicMock()
    client.paginate = empty_vault_pages
    client.beta.vaults.create = AsyncMock(
        return_value=SimpleNamespace(
            id="vault_new", display_name="port-mcp-user@example.com"
        )
    )
    client.beta.vaults.credentials.create = AsyncMock(
        return_value=SimpleNamespace(id="cred_new")
    )
    client.beta.vaults.credentials.update = AsyncMock()
    mock_ocean = mock_ocean_with_client_secret()

    with (
        patch("claude_managed_agents.actions.port_mcp_utils.ocean", mock_ocean),
        patch(
            "claude_managed_agents.actions.port_mcp_utils.get_run_access_token",
            return_value="tok_abc",
        ),
    ):
        vault = await get_or_create_mcp_vault(client, "port-mcp-user@example.com")
        binding = await ensure_port_mcp_credential(
            client,
            workflow_run_with_port_mcp(),
            vault.id,
            "https://mcp.getport.io/v1",
        )

    assert binding == PortMcpBinding(
        mcp_server_url="https://mcp.getport.io/v1",
        vault_id="vault_new",
        credential_id="cred_new",
    )
    assert (
        client.beta.vaults.create.await_args.kwargs["display_name"]
        == "port-mcp-user@example.com"
    )
    auth = client.beta.vaults.credentials.create.await_args.kwargs["auth"]
    assert auth == {
        "type": "static_bearer",
        "token": "tok_abc",
        "mcp_server_url": "https://mcp.getport.io/v1",
    }
    client.beta.vaults.credentials.update.assert_not_awaited()


async def _created_credential(url: str) -> dict[str, Any]:
    client = MagicMock()
    client.paginate = empty_vault_pages
    client.beta.vaults.credentials.create = AsyncMock(
        return_value=SimpleNamespace(id="cred_new")
    )
    with (
        patch(
            "claude_managed_agents.actions.port_mcp_utils.ocean",
            mock_ocean_with_client_secret(),
        ),
        patch(
            "claude_managed_agents.actions.port_mcp_utils.get_run_access_token",
            return_value="tok_abc",
        ),
    ):
        await ensure_port_mcp_credential(
            client, workflow_run_with_port_mcp(), "vault_1", url
        )
    return cast(dict[str, Any], client.beta.vaults.credentials.create.await_args.kwargs)


@pytest.mark.asyncio
async def test_credential_name_leaves_out_a_long_skills_query() -> None:
    skills = ",".join(f"skills%2Fsome-long-skill-name-{n}" for n in range(20))
    url = f"https://mcp.getport.io/v1/virtual-server/_factory_executer?line=a_line_with_a_long_identifier&skills={skills}"

    created = await _created_credential(url)

    assert re.fullmatch(
        r"port-virtual-_factory_executer-[0-9a-f]{8}", created["display_name"]
    )
    assert created["auth"]["mcp_server_url"] == url


@pytest.mark.asyncio
async def test_credential_names_differ_by_query() -> None:
    base = "https://mcp.getport.io/v1/virtual-server/_factory_executer"

    first = await _created_credential(f"{base}?line=a&skills=x")
    second = await _created_credential(f"{base}?line=b&skills=x")

    assert first["display_name"] != second["display_name"]


@pytest.mark.asyncio
async def test_credential_name_ignores_a_slash_in_the_query() -> None:
    url = "https://mcp.getport.io/v1/virtual-server/_factory_executer?skills=a/b"

    created = await _created_credential(url)

    assert re.fullmatch(
        r"port-virtual-_factory_executer-[0-9a-f]{8}", created["display_name"]
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("url", "display_name"),
    [
        ("https://mcp.getport.io/v1", "port-mcp"),
        ("https://mcp.getport.io/v1/virtual-server/payments", "port-virtual-payments"),
    ],
)
async def test_credential_name_without_query_is_unchanged(
    url: str, display_name: str
) -> None:
    created = await _created_credential(url)

    assert created["display_name"] == display_name


@pytest.mark.asyncio
async def test_ensure_port_mcp_binding_updates_existing_credential() -> None:
    from datetime import datetime

    from anthropic.types.beta.vaults.beta_managed_agents_credential import (
        BetaManagedAgentsCredential,
    )
    from anthropic.types.beta.vaults.beta_managed_agents_static_bearer_auth_response import (
        BetaManagedAgentsStaticBearerAuthResponse,
    )

    existing_vault = SimpleNamespace(
        id="vault_1", display_name="port-mcp-user@example.com"
    )
    existing_cred = BetaManagedAgentsCredential(
        id="cred_1",
        display_name="port-mcp",
        type="vault_credential",
        vault_id="vault_1",
        metadata={},
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        updated_at=datetime(2026, 1, 1, tzinfo=UTC),
        auth=BetaManagedAgentsStaticBearerAuthResponse(
            type="static_bearer",
            mcp_server_url="https://mcp.getport.io/v1",
        ),
    )
    pages: Iterator[list[Any]] = iter([[existing_vault], [existing_cred]])

    async def _paginate(*_a: Any, **_k: Any) -> AsyncIterator[list[Any]]:
        yield next(pages)

    client = MagicMock()
    client.paginate = _paginate
    client.beta.vaults.create = AsyncMock()
    client.beta.vaults.credentials.create = AsyncMock()
    client.beta.vaults.credentials.update = AsyncMock()
    mock_ocean = mock_ocean_with_client_secret()

    with (
        patch("claude_managed_agents.actions.port_mcp_utils.ocean", mock_ocean),
        patch(
            "claude_managed_agents.actions.port_mcp_utils.get_run_access_token",
            return_value="tok_abc",
        ),
    ):
        vault = await get_or_create_mcp_vault(client, "port-mcp-user@example.com")
        binding = await ensure_port_mcp_credential(
            client,
            workflow_run_with_port_mcp(),
            vault.id,
            "https://mcp.getport.io/v1",
        )

    assert binding == PortMcpBinding(
        mcp_server_url="https://mcp.getport.io/v1",
        vault_id="vault_1",
        credential_id="cred_1",
    )
    client.beta.vaults.create.assert_not_awaited()
    client.beta.vaults.credentials.create.assert_not_awaited()
    client.beta.vaults.credentials.update.assert_awaited_once_with(
        "cred_1",
        vault_id="vault_1",
        auth={
            "type": "static_bearer",
            "token": "tok_abc",
        },
    )


def test_build_session_agent_overrides_replaces_port_family() -> None:
    from anthropic.types.beta.beta_managed_agents_mcp_server_url_definition import (
        BetaManagedAgentsMCPServerURLDefinition,
    )

    agent = MagicMock()
    agent.id = "agent_1"
    agent.version = 2
    agent.mcp_servers = [
        BetaManagedAgentsMCPServerURLDefinition(
            type="url", name=PORT_MCP_SERVER_NAME, url="https://mcp.getport.io/v1"
        ),
        BetaManagedAgentsMCPServerURLDefinition(
            type="url", name="other", url="https://example.com/mcp"
        ),
    ]
    agent.tools = [
        {
            "type": "mcp_toolset",
            "mcp_server_name": PORT_MCP_SERVER_NAME,
            "default_config": {"enabled": True},
        },
        {"type": "mcp_toolset", "mcp_server_name": "other", "default_config": {}},
    ]

    with patch(
        "claude_managed_agents.actions.port_mcp_utils.ocean",
        SimpleNamespace(
            config=SimpleNamespace(
                port=SimpleNamespace(mcp_url="https://mcp.getport.io/v1")
            )
        ),
    ):
        overrides = _overrides(
            agent,
            ["https://mcp.port.io/v1/virtual-server/_factory_executer"],
        )

    assert overrides["type"] == "agent_with_overrides"
    assert overrides["id"] == "agent_1"
    names = {s["name"] for s in overrides["mcp_servers"]}
    assert names == {"other", "port-virtual-mcp-_factory_executer"}
    toolset_names = {
        t["mcp_server_name"]
        for t in overrides["tools"]
        if t.get("type") == "mcp_toolset"
    }
    assert toolset_names == {"other", "port-virtual-mcp-_factory_executer"}


def test_build_session_agent_overrides_drops_toolset_when_session_url_replaces_agent_server() -> (
    None
):
    from anthropic.types.beta.beta_managed_agents_mcp_server_url_definition import (
        BetaManagedAgentsMCPServerURLDefinition,
    )

    shared_url = "https://example.com/mcp"
    agent = MagicMock()
    agent.id = "agent_1"
    agent.version = 1
    agent.mcp_servers = [
        BetaManagedAgentsMCPServerURLDefinition(
            type="url", name="other", url=shared_url
        ),
    ]
    agent.tools = [
        {"type": "mcp_toolset", "mcp_server_name": "other", "default_config": {}},
    ]

    overrides = _overrides(agent, [shared_url])

    assert len(overrides["mcp_servers"]) == 1
    session_name = overrides["mcp_servers"][0]["name"]
    toolset_names = {
        t["mcp_server_name"]
        for t in overrides["tools"]
        if t.get("type") == "mcp_toolset"
    }
    assert toolset_names == {session_name}


def test_build_session_agent_overrides_empty_list_drops_port_family_keeps_other_mcp() -> (
    None
):
    from anthropic.types.beta.beta_managed_agents_mcp_server_url_definition import (
        BetaManagedAgentsMCPServerURLDefinition,
    )

    keep_tool = {"type": "mcp_toolset", "mcp_server_name": "other"}
    old_virtual_tool = {
        "type": "mcp_toolset",
        "mcp_server_name": "port-virtual-mcp-old",
    }
    port_tool = {"type": "mcp_toolset", "mcp_server_name": PORT_MCP_SERVER_NAME}

    agent = MagicMock()
    agent.id = "agent_1"
    agent.version = 1
    agent.mcp_servers = [
        BetaManagedAgentsMCPServerURLDefinition(
            type="url", name="other", url="https://example.com"
        ),
        BetaManagedAgentsMCPServerURLDefinition(
            type="url",
            name="port-virtual-mcp-old",
            url="https://mcp.getport.io/v1/virtual-server/old",
        ),
        BetaManagedAgentsMCPServerURLDefinition(
            type="url",
            name=PORT_MCP_SERVER_NAME,
            url="https://mcp.getport.io/v1",
        ),
    ]
    agent.tools = [keep_tool, old_virtual_tool, port_tool]

    result = build_session_agent_overrides(agent, [])

    assert {s["name"] for s in result["mcp_servers"]} == {"other"}
    assert result["tools"] == [keep_tool]


ALWAYS_ALLOW = {"type": "always_allow"}
FACTORY_EXECUTER_URL = (
    "https://mcp.getport.io/v1/virtual-server/_factory_executer?line=a&skills="
)


def _agent_with_port_allowlist(server_name: str, url: str) -> MagicMock:
    from anthropic.types.beta.beta_managed_agents_mcp_server_url_definition import (
        BetaManagedAgentsMCPServerURLDefinition,
    )
    from anthropic.types.beta.beta_managed_agents_mcp_toolset import (
        BetaManagedAgentsMCPToolset,
    )

    agent = MagicMock()
    agent.id = "agent_1"
    agent.version = 1
    agent.mcp_servers = [
        BetaManagedAgentsMCPServerURLDefinition(type="url", name=server_name, url=url)
    ]
    agent.tools = [
        BetaManagedAgentsMCPToolset.model_validate(
            {
                "type": "mcp_toolset",
                "mcp_server_name": server_name,
                "default_config": {
                    "enabled": False,
                    "permission_policy": ALWAYS_ALLOW,
                },
                "configs": [
                    {
                        "name": "list_entities",
                        "enabled": True,
                        "permission_policy": {"type": "always_ask"},
                    }
                ],
            }
        )
    ]
    return agent


@pytest.mark.parametrize(
    "server_name,url",
    [
        ("mcp.port.io", "https://mcp.port.io/v1"),
        ("mcp.port.io", "https://mcp.getport.io/v1/"),
        (PORT_MCP_SERVER_NAME, "https://mcp.getport.io/v1"),
    ],
)
def test_build_session_agent_overrides_keeps_port_mcp_allowlist(
    server_name: str, url: str
) -> None:
    agent = _agent_with_port_allowlist(server_name, url)

    result = _overrides(agent, [port_mcp_base_url(), FACTORY_EXECUTER_URL])

    assert [(s["name"], s["url"]) for s in result["mcp_servers"]] == [
        (PORT_MCP_SERVER_NAME, "https://mcp.getport.io/v1"),
        ("port-virtual-mcp-_factory_executer", FACTORY_EXECUTER_URL),
    ]
    assert result["tools"] == [
        {
            "type": "mcp_toolset",
            "mcp_server_name": PORT_MCP_SERVER_NAME,
            "default_config": {"enabled": False, "permission_policy": ALWAYS_ALLOW},
            "configs": [
                {
                    "name": "list_entities",
                    "enabled": True,
                    "permission_policy": ALWAYS_ALLOW,
                }
            ],
        },
        {
            "type": "mcp_toolset",
            "mcp_server_name": "port-virtual-mcp-_factory_executer",
            "default_config": {"enabled": True, "permission_policy": ALWAYS_ALLOW},
        },
    ]


def test_build_session_agent_overrides_empty_list_drops_port_mcp_under_another_name() -> (
    None
):
    agent = _agent_with_port_allowlist("mcp.port.io", "https://mcp.port.io/v1")

    result = _overrides(agent, [])

    assert result["mcp_servers"] == []
    assert result["tools"] == []


@pytest.mark.asyncio
async def test_ensure_port_mcp_binding_creates_virtual_credentials() -> None:
    client = MagicMock()
    client.paginate = empty_vault_pages
    client.beta.vaults.create = AsyncMock(
        return_value=SimpleNamespace(id="vault_new", display_name="vault")
    )
    client.beta.vaults.credentials.create = AsyncMock(
        side_effect=[
            SimpleNamespace(id="cred_port"),
            SimpleNamespace(id="cred_virtual"),
        ]
    )
    client.beta.vaults.credentials.update = AsyncMock()
    mock_ocean = mock_ocean_with_client_secret()

    with (
        patch("claude_managed_agents.actions.port_mcp_utils.ocean", mock_ocean),
        patch(
            "claude_managed_agents.actions.port_mcp_utils.get_run_access_token",
            return_value="tok_abc",
        ),
    ):
        vault = await get_or_create_mcp_vault(client, "vault")
        bindings = [
            await ensure_port_mcp_credential(
                client,
                workflow_run_with_port_mcp(),
                vault.id,
                url,
            )
            for url in [
                "https://mcp.getport.io/v1",
                "https://mcp.getport.io/v1/virtual-server/payments",
            ]
        ]

    assert bindings == [
        PortMcpBinding(
            mcp_server_url="https://mcp.getport.io/v1",
            vault_id="vault_new",
            credential_id="cred_port",
        ),
        PortMcpBinding(
            mcp_server_url="https://mcp.getport.io/v1/virtual-server/payments",
            vault_id="vault_new",
            credential_id="cred_virtual",
        ),
    ]
    assert client.beta.vaults.credentials.create.await_count == 2


def _api_status_error(status: int) -> APIStatusError:
    request = httpx.Request(
        "POST", "https://api.anthropic.com/v1/vaults/v/credentials/c"
    )
    return APIStatusError(
        "conflict",
        response=httpx.Response(status, request=request),
        body=None,
    )


@pytest.mark.asyncio
async def test_remint_retries_on_409_then_succeeds() -> None:
    client = MagicMock()
    client.beta.vaults.credentials.update = AsyncMock(
        side_effect=[_api_status_error(409), None]
    )
    binding = PortMcpBinding(
        mcp_server_url="https://mcp.getport.io/v1",
        vault_id="vault_1",
        credential_id="cred_1",
    )

    with patch(
        "claude_managed_agents.actions.port_mcp_utils.get_run_access_token",
        return_value="tok_abc",
    ):
        await remint_port_mcp_credential(client, workflow_run_with_port_mcp(), binding)

    assert client.beta.vaults.credentials.update.await_count == 2


@pytest.mark.asyncio
async def test_remint_raises_after_exhausted_409_retries() -> None:
    client = MagicMock()
    client.beta.vaults.credentials.update = AsyncMock(
        side_effect=_api_status_error(409)
    )
    binding = PortMcpBinding(
        mcp_server_url="https://mcp.getport.io/v1",
        vault_id="vault_1",
        credential_id="cred_1",
    )

    with (
        patch(
            "claude_managed_agents.actions.port_mcp_utils.get_run_access_token",
            return_value="tok_abc",
        ),
        pytest.raises(APIStatusError) as raised,
    ):
        await remint_port_mcp_credential(client, workflow_run_with_port_mcp(), binding)

    assert raised.value.status_code == 409
    assert client.beta.vaults.credentials.update.await_count == 3


_BASE_URL = "https://mcp.getport.io/v1"
_FACTORY_URL = f"{_BASE_URL}/virtual-server/_factory_executer"
_NOW = datetime.now(UTC)


def _credential(
    credential_id: str, url: str, idle: timedelta, archived: bool = False
) -> BetaManagedAgentsCredential:
    return BetaManagedAgentsCredential(
        id=credential_id,
        display_name=credential_id,
        type="vault_credential",
        vault_id="vault_1",
        metadata={},
        created_at=_NOW - idle,
        updated_at=_NOW - idle,
        archived_at=_NOW if archived else None,
        auth=BetaManagedAgentsStaticBearerAuthResponse(
            type="static_bearer", mcp_server_url=url
        ),
    )


def _factory_credential(
    n: int, idle: timedelta, archived: bool = False
) -> BetaManagedAgentsCredential:
    return _credential(
        f"cred_{n}", f"{_FACTORY_URL}?line=l&skills=s{n}", idle, archived
    )


def _recent_factory_credentials(count: int) -> list[BetaManagedAgentsCredential]:
    return [_factory_credential(n, timedelta(hours=n)) for n in range(1, count + 1)]


def _delete_client(side_effect: Any = None) -> MagicMock:
    client = MagicMock()
    client.beta.vaults.credentials.delete = AsyncMock(side_effect=side_effect)
    return client


def _deleted(client: MagicMock) -> list[str]:
    return [c.args[0] for c in client.beta.vaults.credentials.delete.await_args_list]


def _not_found() -> NotFoundError:
    request = httpx.Request(
        "DELETE", "https://api.anthropic.com/v1/vaults/v/credentials/c"
    )
    return NotFoundError(
        "not found", response=httpx.Response(404, request=request), body=None
    )


@pytest.mark.asyncio
async def test_prune_deletes_virtual_mcp_credentials_unused_for_7_days() -> None:
    client = _delete_client()
    credentials = [
        _factory_credential(1, timedelta(days=8)),
        _factory_credential(2, timedelta(days=6)),
        _credential("cred_vmcp", f"{_BASE_URL}/virtual-server/x", timedelta(days=30)),
        _credential("cred_port", _BASE_URL, timedelta(days=30)),
        _credential("cred_customer", "https://example.com/mcp", timedelta(days=30)),
    ]

    await prune_virtual_mcp_credentials(client, "vault_1", credentials)

    assert _deleted(client) == ["cred_vmcp", "cred_1"]
    client.beta.vaults.credentials.delete.assert_any_await("cred_1", vault_id="vault_1")


@pytest.mark.asyncio
async def test_prune_evicts_the_least_recently_used_virtual_mcp_of_a_full_vault() -> (
    None
):
    client = _delete_client()
    credentials = [
        _credential("cred_port", _BASE_URL, timedelta(days=30)),
        _credential("cred_customer", "https://example.com/mcp", timedelta(days=30)),
        _credential("cred_vmcp", f"{_BASE_URL}/virtual-server/x", timedelta(days=2)),
        *_recent_factory_credentials(VAULT_CREDENTIALS_CAP - 3),
    ]

    await prune_virtual_mcp_credentials(client, "vault_1", credentials)

    assert _deleted(client) == ["cred_vmcp"]


@pytest.mark.asyncio
async def test_prune_keeps_recent_credentials_while_the_vault_has_room() -> None:
    client = _delete_client()

    await prune_virtual_mcp_credentials(
        client,
        "vault_1",
        _recent_factory_credentials(VAULT_CREDENTIALS_CAP - 1),
    )

    assert _deleted(client) == []


@pytest.mark.asyncio
async def test_prune_ignores_archived_credentials() -> None:
    client = _delete_client()
    credentials = [
        *_recent_factory_credentials(VAULT_CREDENTIALS_CAP - 1),
        _factory_credential(99, timedelta(days=30), archived=True),
    ]

    await prune_virtual_mcp_credentials(client, "vault_1", credentials)

    assert _deleted(client) == []


@pytest.mark.asyncio
async def test_prune_fails_when_a_full_vault_has_nothing_it_may_delete() -> None:
    client = _delete_client()
    credentials = [
        _credential(f"cred_{n}", f"https://example.com/mcp/{n}", timedelta(days=30))
        for n in range(VAULT_CREDENTIALS_LIMIT)
    ]

    with pytest.raises(RuntimeError, match="holds 20 credentials"):
        await prune_virtual_mcp_credentials(client, "vault_1", credentials)

    assert _deleted(client) == []


@pytest.mark.asyncio
async def test_prune_evicts_nothing_recent_when_a_stale_credential_makes_room() -> None:
    client = _delete_client()
    credentials = [
        *_recent_factory_credentials(VAULT_CREDENTIALS_CAP - 1),
        _factory_credential(99, timedelta(days=8)),
    ]

    await prune_virtual_mcp_credentials(client, "vault_1", credentials)

    assert _deleted(client) == ["cred_99"]


@pytest.mark.asyncio
async def test_prune_allows_adding_over_the_cap_while_claude_has_room() -> None:
    client = _delete_client()
    credentials = [
        _credential(f"cred_{n}", f"https://example.com/mcp/{n}", timedelta(days=30))
        for n in range(VAULT_CREDENTIALS_LIMIT - 1)
    ]

    await prune_virtual_mcp_credentials(client, "vault_1", credentials)

    assert _deleted(client) == []


@pytest.mark.asyncio
async def test_prune_skips_credentials_already_deleted() -> None:
    client = _delete_client(side_effect=[_not_found(), None])
    credentials = [
        _factory_credential(1, timedelta(days=9)),
        _factory_credential(2, timedelta(days=8)),
    ]

    await prune_virtual_mcp_credentials(client, "vault_1", credentials)

    assert _deleted(client) == ["cred_1", "cred_2"]


def _vault_client(credentials: list[BetaManagedAgentsCredential]) -> MagicMock:
    async def _paginate(*_a: Any, **_k: Any) -> AsyncIterator[list[Any]]:
        yield credentials

    client = _delete_client()
    client.paginate = _paginate
    client.beta.vaults.credentials.create = AsyncMock(
        return_value=SimpleNamespace(id="cred_new")
    )
    client.beta.vaults.credentials.update = AsyncMock()
    return client


@pytest.mark.asyncio
async def test_ensure_port_mcp_credential_prunes_before_creating() -> None:
    client = _vault_client([_factory_credential(1, timedelta(days=8))])

    with (
        patch(
            "claude_managed_agents.actions.port_mcp_utils.ocean",
            mock_ocean_with_client_secret(),
        ),
        patch(
            "claude_managed_agents.actions.port_mcp_utils.get_run_access_token",
            return_value="tok_abc",
        ),
    ):
        binding = await ensure_port_mcp_credential(
            client, workflow_run_with_port_mcp(), "vault_1", f"{_FACTORY_URL}?skills=a"
        )

    assert binding.credential_id == "cred_new"
    assert _deleted(client) == ["cred_1"]
    client.beta.vaults.credentials.create.assert_awaited_once()


@pytest.mark.asyncio
async def test_ensure_port_mcp_credential_does_not_prune_when_reusing() -> None:
    client = _vault_client([_factory_credential(1, timedelta(days=8))])

    with (
        patch(
            "claude_managed_agents.actions.port_mcp_utils.ocean",
            mock_ocean_with_client_secret(),
        ),
        patch(
            "claude_managed_agents.actions.port_mcp_utils.get_run_access_token",
            return_value="tok_abc",
        ),
    ):
        binding = await ensure_port_mcp_credential(
            client,
            workflow_run_with_port_mcp(),
            "vault_1",
            f"{_FACTORY_URL}?line=l&skills=s1",
        )

    assert binding.credential_id == "cred_1"
    assert _deleted(client) == []
    client.beta.vaults.credentials.create.assert_not_awaited()
    client.beta.vaults.credentials.update.assert_awaited_once()
