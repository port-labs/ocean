from collections.abc import Callable
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock

import pytest

from azure_integration.copilot_studio.clients.http.base_client import (
    CopilotStudioHttpClient,
)
from azure_integration.copilot_studio.core.exporters.agent import AgentExporter
from azure_integration.copilot_studio.core.exporters.agent.options import (
    ListAgentsOptions,
    SingleAgentOptions,
)
from azure_integration.copilot_studio.helpers.exceptions import CopilotStudioApiError
from azure_integration.copilot_studio.kinds import AgentResourceConfig
from azure_integration.overrides import AzurePortAppConfig
from azure_integration.utils import ResourceKindsWithSpecialHandling

ORG_PATH_PREFIX = "RetrieveCurrentOrganization"


def _response(payload: dict[str, Any]) -> MagicMock:
    response = MagicMock()
    response.is_error = False
    response.content = b"x"
    response.json.return_value = payload
    return response


def _dataverse_client(
    env_url: str, env_id: str, pages: list[dict[str, Any]]
) -> tuple[CopilotStudioHttpClient, AsyncMock]:
    """Real client over a mocked transport so OData pagination is exercised."""
    token_provider = MagicMock()
    token_provider.authorization_headers = AsyncMock(return_value={})
    client = CopilotStudioHttpClient(
        base_url=f"{env_url}/api/data/v9.2",
        scope=f"{env_url}/.default",
        token_provider=token_provider,
    )
    bot_pages = iter(pages)

    async def request(method: str, url: str, **_: Any) -> MagicMock:
        if ORG_PATH_PREFIX in url:
            return _response({"Detail": {"EnvironmentId": env_id}})
        return _response(next(bot_pages))

    http_request = AsyncMock(side_effect=request)
    client._http = MagicMock()
    client._http.request = http_request
    return client, http_request


async def _collect(exporter: AgentExporter, urls: list[str]) -> list[Any]:
    return [
        item
        async for batch in exporter.get_resources(
            ListAgentsOptions(environment_urls=urls)
        )
        for item in batch
    ]


async def test_paginates_bots_and_attaches_environment() -> None:
    env_url = "https://a.crm.dynamics.com"
    client, http_request = _dataverse_client(
        env_url,
        "env-a",
        [
            {
                "value": [{"botid": "b1", "name": "One"}],
                "@odata.nextLink": f"{env_url}/api/data/v9.2/bots?$skiptoken=2",
            },
            {"value": [{"botid": "b2", "name": "Two"}]},
        ],
    )

    items = await _collect(AgentExporter(lambda _: client), [env_url])

    environment = {
        "EnvironmentId": "env-a",
        "id": "env-a",
        "displayName": None,
        "region": None,
        "type": None,
        "url": env_url,
    }
    assert items == [
        {"botid": "b1", "name": "One", "__environment": environment},
        {"botid": "b2", "name": "Two", "__environment": environment},
    ]
    requested = [call.args[1] for call in http_request.await_args_list]
    assert requested[1] == f"{env_url}/api/data/v9.2/bots"
    assert requested[2].endswith("$skiptoken=2")


async def test_skips_unreachable_environments() -> None:
    ok, _ = _dataverse_client(
        "https://a.crm.dynamics.com", "env-a", [{"value": [{"botid": "b1"}]}]
    )
    denied = MagicMock()
    denied.send_api_request = AsyncMock(
        side_effect=CopilotStudioApiError("nope", status_code=403)
    )
    clients = {"https://a.crm.dynamics.com": ok, "https://b.crm.dynamics.com": denied}

    get_client = cast(Callable[[str], CopilotStudioHttpClient], clients.__getitem__)
    items = await _collect(
        AgentExporter(get_client),
        ["https://a.crm.dynamics.com", "https://b.crm.dynamics.com"],
    )

    assert [item["botid"] for item in items] == ["b1"]


async def test_raises_non_access_errors() -> None:
    failing = MagicMock()
    failing.send_api_request = AsyncMock(
        side_effect=CopilotStudioApiError("boom", status_code=500)
    )
    with pytest.raises(ExceptionGroup):
        await _collect(AgentExporter(lambda _: failing), ["https://a.crm.dynamics.com"])


async def test_no_environments_yields_nothing() -> None:
    assert await _collect(AgentExporter(MagicMock()), []) == []


async def test_get_resource_reads_single_bot() -> None:
    client = MagicMock()
    client.send_api_request = AsyncMock(
        side_effect=[
            {"Detail": {"EnvironmentId": "env-a"}},
            {"botid": "b1", "name": "One"},
        ]
    )
    item = await AgentExporter(lambda _: client).get_resource(
        SingleAgentOptions(environment_url="https://a.crm.dynamics.com", agent_id="b1")
    )
    assert item == {
        "botid": "b1",
        "name": "One",
        "__environment": {
            "EnvironmentId": "env-a",
            "id": "env-a",
            "displayName": None,
            "region": None,
            "type": None,
            "url": "https://a.crm.dynamics.com",
        },
    }
    assert client.send_api_request.await_args_list[1].args[0] == "bots(b1)"


def test_port_app_config_parses_agent_kind() -> None:
    config = AzurePortAppConfig.parse_obj(
        {
            "resources": [
                {
                    "kind": "copilot-studio-agent",
                    "selector": {"query": "true"},
                    "port": {
                        "entity": {
                            "mappings": {
                                "identifier": ".botid",
                                "blueprint": '"copilotStudioAgent"',
                            }
                        }
                    },
                }
            ]
        }
    )
    assert isinstance(config.resources[0], AgentResourceConfig)
    assert (
        "copilot-studio-agent" in ResourceKindsWithSpecialHandling.__members__.values()
    )
