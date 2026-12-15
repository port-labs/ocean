from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Any, cast
from collections.abc import AsyncIterator, Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from anthropic import APIConnectionError, APIStatusError, APITimeoutError
import httpx

from claude_managed_agents.actions.port_mcp_utils import (
    PORT_MCP_SERVER_NAME,
    PortMcpBinding,
    _credential_display_name,
    _is_port_family_mcp_name,
    _is_vault_credential_url_matching,
    _normalize_port_mcp_url,
    build_session_agent_overrides,
    ensure_port_mcp_credential,
    get_or_create_mcp_vault,
    is_port_mcp_url,
    mcp_server_name_for_url,
    port_mcp_base_url,
    remint_port_mcp_credential,
)


from tests.action_test_helpers import (
    empty_vault_pages,
    mock_ocean_with_client_secret,
    workflow_run_with_port_mcp,
)
from datetime import UTC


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


def _with_mcp_base(url: str = "https://mcp.getport.io/v1") -> Any:
    return patch(
        "claude_managed_agents.actions.port_mcp_utils.ocean",
        SimpleNamespace(config=SimpleNamespace(port=SimpleNamespace(mcp_url=url))),
    )


def _static_bearer_credential(credential_id: str, url: str, updated_at: Any) -> Any:
    from datetime import datetime

    from anthropic.types.beta.vaults.beta_managed_agents_credential import (
        BetaManagedAgentsCredential,
    )
    from anthropic.types.beta.vaults.beta_managed_agents_static_bearer_auth_response import (
        BetaManagedAgentsStaticBearerAuthResponse,
    )

    return BetaManagedAgentsCredential(
        id=credential_id,
        display_name=credential_id,
        type="vault_credential",
        vault_id="vault_1",
        metadata={},
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        updated_at=updated_at,
        auth=BetaManagedAgentsStaticBearerAuthResponse(
            type="static_bearer", mcp_server_url=url
        ),
    )


def test_is_port_mcp_url_ignores_query_and_trailing_slash() -> None:
    with _with_mcp_base():
        assert is_port_mcp_url("https://mcp.port.io/v1?x=1")
        assert is_port_mcp_url("https://mcp.getport.io/v1/?x=1")
        assert is_port_mcp_url(
            "https://mcp.getport.io/v1/virtual-server/_factory_executer/?factory_line=a"
        )
        assert not is_port_mcp_url("https://mcp.getport.io/v10?x=1")
        assert not is_port_mcp_url("https://example.com/mcp?u=https://mcp.port.io/v1")


def test_normalize_keeps_query_and_strips_only_path_slash() -> None:
    with _with_mcp_base():
        assert (
            _normalize_port_mcp_url("https://mcp.port.io/v1/virtual-server/x/?a=1")
            == "https://mcp.port.io/v1/virtual-server/x?a=1"
        )
        assert (
            _normalize_port_mcp_url("https://mcp.port.io/v1?path=foo/")
            == "https://mcp.port.io/v1?path=foo/"
        )
        assert (
            _normalize_port_mcp_url("https://mcp.port.io/v1?u=a.getport.io/b")
            == "https://mcp.port.io/v1?u=a.getport.io/b"
        )
        assert _normalize_port_mcp_url("https://mcp.port.io/v1/#frag") == (
            "https://mcp.port.io/v1"
        )


def test_normalize_leaves_customer_urls_as_before() -> None:
    with _with_mcp_base():
        assert (
            _normalize_port_mcp_url("https://customer.example/mcp/?k=v")
            == "https://customer.example/mcp/?k=v"
        )
        assert (
            _normalize_port_mcp_url("https://customer.example/mcp/")
            == "https://customer.example/mcp"
        )


def test_malformed_urls_are_not_port_urls() -> None:
    with _with_mcp_base():
        assert not is_port_mcp_url("https://mcp.port.io:abc/v1")
        assert not is_port_mcp_url("https://mcp.port.io:99999/v1")
        assert mcp_server_name_for_url("https://mcp.port.io:abc/v1").startswith("mcp-")
        assert (
            _normalize_port_mcp_url("https://customer.example:abc/mcp/")
            == "https://customer.example:abc/mcp"
        )


def test_names_without_query_are_unchanged() -> None:
    with _with_mcp_base():
        assert mcp_server_name_for_url("https://mcp.port.io/v1/") == "port"
        assert (
            mcp_server_name_for_url("https://mcp.getport.io/v1/virtual-server/x")
            == "port-virtual-mcp-x"
        )
        assert _credential_display_name("https://mcp.getport.io/v1") == "port-mcp"
        assert _credential_display_name("https://mcp.port.io/v1") == "port-mcp"
        assert (
            _credential_display_name("https://mcp.getport.io/v1/virtual-server/x")
            == "port-virtual-x"
        )


def test_names_with_query_get_a_stable_per_query_suffix() -> None:
    line_a = "https://mcp.getport.io/v1/virtual-server/_factory_executer?factory_line=a"
    line_b = "https://mcp.getport.io/v1/virtual-server/_factory_executer?factory_line=b"
    with _with_mcp_base():
        name_a = mcp_server_name_for_url(line_a)
        name_b = mcp_server_name_for_url(line_b)
        assert re.fullmatch(r"port-virtual-mcp-_factory_executer-[0-9a-f]{8}", name_a)
        assert name_a != name_b
        assert name_a == mcp_server_name_for_url(line_a)
        assert re.fullmatch(
            r"port-[0-9a-f]{8}", mcp_server_name_for_url("https://mcp.port.io/v1?x=1")
        )
        display = _credential_display_name(line_a)
        assert re.fullmatch(r"port-virtual-_factory_executer-[0-9a-f]{8}", display)
        assert "?" not in display


def test_port_family_name_detection() -> None:
    assert _is_port_family_mcp_name("port")
    assert _is_port_family_mcp_name("port-1a2b3c4d")
    assert _is_port_family_mcp_name("port-virtual-mcp-x-1a2b3c4d")
    assert not _is_port_family_mcp_name("port-customer-tools")
    assert not _is_port_family_mcp_name("portal")


def test_build_session_agent_overrides_with_two_queries_of_same_vmcp() -> None:
    agent = MagicMock()
    agent.id = "agent_1"
    agent.version = 1
    agent.mcp_servers = []
    agent.tools = []
    urls = [
        "https://mcp.getport.io/v1/virtual-server/_factory_executer?factory_line=a",
        "https://mcp.getport.io/v1/virtual-server/_factory_executer?factory_line=b",
    ]
    with _with_mcp_base():
        result = _overrides(agent, urls)

    assert [server["url"] for server in result["mcp_servers"]] == urls
    names = [server["name"] for server in result["mcp_servers"]]
    assert len(set(names)) == 2
    assert [tool["mcp_server_name"] for tool in result["tools"]] == names


@pytest.mark.asyncio
async def test_ensure_credential_with_query_deletes_only_stale_siblings() -> None:
    from datetime import datetime, timedelta

    now = datetime.now(UTC)
    old = now - timedelta(days=2)
    base = "https://mcp.getport.io/v1/virtual-server/_factory_executer"
    target = f"{base}?factory_line=a"
    credentials = [
        _static_bearer_credential("cred_target", target, old),
        _static_bearer_credential("cred_stale", f"{base}?factory_line=b", old),
        _static_bearer_credential("cred_recent", f"{base}?factory_line=c", now),
        _static_bearer_credential("cred_plain", base, old),
        _static_bearer_credential(
            "cred_other_vmcp", "https://mcp.getport.io/v1/virtual-server/y?q=1", old
        ),
        _static_bearer_credential("cred_port", "https://mcp.getport.io/v1", old),
    ]

    async def _paginate(*_a: Any, **_k: Any) -> AsyncIterator[list[Any]]:
        yield credentials

    client = MagicMock()
    client.paginate = _paginate
    client.beta.vaults.credentials.create = AsyncMock()
    client.beta.vaults.credentials.update = AsyncMock()
    client.beta.vaults.credentials.delete = AsyncMock()

    with (
        _with_mcp_base(),
        patch(
            "claude_managed_agents.actions.port_mcp_utils.get_run_access_token",
            return_value="tok_abc",
        ),
    ):
        binding = await ensure_port_mcp_credential(
            client, workflow_run_with_port_mcp(), "vault_1", target
        )

    assert binding.credential_id == "cred_target"
    client.beta.vaults.credentials.create.assert_not_awaited()
    client.beta.vaults.credentials.delete.assert_awaited_once_with(
        "cred_stale", vault_id="vault_1"
    )


@pytest.mark.asyncio
async def test_ensure_credential_without_query_never_deletes() -> None:
    from datetime import datetime, timedelta

    old = datetime.now(UTC) - timedelta(days=2)
    base = "https://mcp.getport.io/v1/virtual-server/_factory_executer"
    credentials = [
        _static_bearer_credential("cred_stale_query", f"{base}?factory_line=b", old),
    ]

    async def _paginate(*_a: Any, **_k: Any) -> AsyncIterator[list[Any]]:
        yield credentials

    client = MagicMock()
    client.paginate = _paginate
    client.beta.vaults.credentials.create = AsyncMock(
        return_value=SimpleNamespace(id="cred_new")
    )
    client.beta.vaults.credentials.delete = AsyncMock()

    with (
        _with_mcp_base(),
        patch(
            "claude_managed_agents.actions.port_mcp_utils.get_run_access_token",
            return_value="tok_abc",
        ),
    ):
        binding = await ensure_port_mcp_credential(
            client, workflow_run_with_port_mcp(), "vault_1", base
        )

    assert binding.credential_id == "cred_new"
    client.beta.vaults.credentials.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_alias_host_credential_with_same_query_is_kept() -> None:
    from datetime import datetime, timedelta

    old = datetime.now(UTC) - timedelta(days=2)
    path = "/v1/virtual-server/_factory_executer?factory_line=a"
    credentials = [
        _static_bearer_credential("cred_alias", f"https://mcp.port.io{path}", old),
    ]

    async def _paginate(*_a: Any, **_k: Any) -> AsyncIterator[list[Any]]:
        yield credentials

    client = MagicMock()
    client.paginate = _paginate
    client.beta.vaults.credentials.create = AsyncMock(
        return_value=SimpleNamespace(id="cred_new")
    )
    client.beta.vaults.credentials.delete = AsyncMock()

    with (
        _with_mcp_base(),
        patch(
            "claude_managed_agents.actions.port_mcp_utils.get_run_access_token",
            return_value="tok_abc",
        ),
    ):
        binding = await ensure_port_mcp_credential(
            client,
            workflow_run_with_port_mcp(),
            "vault_1",
            f"https://mcp.getport.io{path}",
        )

    assert binding.credential_id == "cred_new"
    client.beta.vaults.credentials.delete.assert_not_awaited()


def _delete_errors() -> list[Exception]:
    request = httpx.Request("DELETE", "https://x")
    return [
        APIStatusError(
            "not found", response=httpx.Response(404, request=request), body=None
        ),
        APIConnectionError(request=request),
        APITimeoutError(request=request),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("error", _delete_errors(), ids=lambda e: type(e).__name__)
async def test_failed_stale_delete_does_not_fail_the_run(error: Exception) -> None:
    from datetime import datetime, timedelta

    old = datetime.now(UTC) - timedelta(days=2)
    base = "https://mcp.getport.io/v1/virtual-server/_factory_executer"
    credentials = [
        _static_bearer_credential("cred_stale", f"{base}?factory_line=b", old),
    ]

    async def _paginate(*_a: Any, **_k: Any) -> AsyncIterator[list[Any]]:
        yield credentials

    client = MagicMock()
    client.paginate = _paginate
    client.beta.vaults.credentials.create = AsyncMock(
        return_value=SimpleNamespace(id="cred_new")
    )
    client.beta.vaults.credentials.delete = AsyncMock(side_effect=error)

    with (
        _with_mcp_base(),
        patch(
            "claude_managed_agents.actions.port_mcp_utils.get_run_access_token",
            return_value="tok_abc",
        ),
    ):
        binding = await ensure_port_mcp_credential(
            client, workflow_run_with_port_mcp(), "vault_1", f"{base}?factory_line=a"
        )

    assert binding.credential_id == "cred_new"
