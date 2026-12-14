from collections.abc import Callable
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock

import pytest

from azure_integration.copilot_studio.clients.http.base_client import (
    CopilotStudioHttpClient,
)
from azure_integration.copilot_studio.core.exporters.agent_component import (
    AgentComponentExporter,
)
from azure_integration.copilot_studio.core.exporters.agent_component.exporter import (
    build_query_params,
    enrich_component,
)
from azure_integration.copilot_studio.core.exporters.agent_component.options import (
    ListAgentComponentsOptions,
    SingleAgentComponentOptions,
)
from azure_integration.copilot_studio.helpers.exceptions import CopilotStudioApiError
from azure_integration.copilot_studio.kinds import AgentComponentResourceConfig
from azure_integration.overrides import AzurePortAppConfig
from azure_integration.utils import ResourceKindsWithSpecialHandling

ORG_PATH_PREFIX = "RetrieveCurrentOrganization"
COMPONENT_ID = "5a4b3c2d-1e0f-4a9b-8c7d-6e5f4a3b2c1d"


def _response(payload: dict[str, Any]) -> MagicMock:
    response = MagicMock()
    response.is_error = False
    response.content = b"x"
    response.json.return_value = payload
    return response


def _dataverse_client(
    env_url: str, env_id: str, pages: list[dict[str, Any]]
) -> tuple[CopilotStudioHttpClient, AsyncMock]:
    token_provider = MagicMock()
    token_provider.authorization_headers = AsyncMock(return_value={})
    client = CopilotStudioHttpClient(
        base_url=f"{env_url}/api/data/v9.2",
        scope=f"{env_url}/.default",
        token_provider=token_provider,
    )
    component_pages = iter(pages)

    async def request(method: str, url: str, **_: Any) -> MagicMock:
        if ORG_PATH_PREFIX in url:
            return _response({"Detail": {"EnvironmentId": env_id}})
        return _response(next(component_pages))

    http_request = AsyncMock(side_effect=request)
    client._http = MagicMock()
    client._http.request = http_request
    return client, http_request


async def _collect(
    exporter: AgentComponentExporter, urls: list[str], types: list[int] | None = None
) -> list[Any]:
    return [
        item
        async for batch in exporter.get_resources(
            ListAgentComponentsOptions(
                environment_urls=urls, component_types=types or []
            )
        )
        for item in batch
    ]


def test_query_params_select_skips_content_and_filters_types() -> None:
    params = build_query_params([9, 0])
    assert "content" not in params["$select"].split(",")
    assert "_parentbotid_value" in params["$select"].split(",")
    assert params["$filter"] == "componenttype eq 9 or componenttype eq 0"
    assert "$filter" not in build_query_params([])


def test_list_options_dedupe_urls_and_component_types() -> None:
    options = ListAgentComponentsOptions(
        environment_urls=["https://a.crm.dynamics.com", "https://a.crm.dynamics.com"],
        component_types=[9, 0, 9],
    )
    assert options.environment_urls == ["https://a.crm.dynamics.com"]
    assert options.component_types == [9, 0]


async def test_paginates_components_and_attaches_environment() -> None:
    env_url = "https://a.crm.dynamics.com"
    client, http_request = _dataverse_client(
        env_url,
        "env-a",
        [
            {
                "value": [{"botcomponentid": "c1", "_parentbotid_value": "b1"}],
                "@odata.nextLink": f"{env_url}/api/data/v9.2/botcomponents?$skiptoken=2",
            },
            {"value": [{"botcomponentid": "c2", "_parentbotid_value": "b1"}]},
        ],
    )

    items = await _collect(AgentComponentExporter(lambda _: client), [env_url], [9])

    environment = {
        "EnvironmentId": "env-a",
        "id": "env-a",
        "displayName": None,
        "region": None,
        "type": None,
        "url": env_url,
    }
    assert items == [
        {
            "botcomponentid": "c1",
            "_parentbotid_value": "b1",
            "__data": None,
            "__environment": environment,
        },
        {
            "botcomponentid": "c2",
            "_parentbotid_value": "b1",
            "__data": None,
            "__environment": environment,
        },
    ]
    requested = [call.args[1] for call in http_request.await_args_list]
    assert http_request.await_args_list[1].kwargs["params"]["$filter"] == (
        "componenttype eq 9"
    )
    assert requested[2].endswith("$skiptoken=2")


async def test_skips_unreachable_environments() -> None:
    ok, _ = _dataverse_client(
        "https://a.crm.dynamics.com", "env-a", [{"value": [{"botcomponentid": "c1"}]}]
    )
    denied = MagicMock()
    denied.send_api_request = AsyncMock(
        side_effect=CopilotStudioApiError("nope", status_code=403)
    )
    clients = {"https://a.crm.dynamics.com": ok, "https://b.crm.dynamics.com": denied}

    get_client = cast(Callable[[str], CopilotStudioHttpClient], clients.__getitem__)
    items = await _collect(
        AgentComponentExporter(get_client),
        ["https://a.crm.dynamics.com", "https://b.crm.dynamics.com"],
    )

    assert [item["botcomponentid"] for item in items] == ["c1"]


async def test_raises_non_access_errors() -> None:
    failing = MagicMock()
    failing.send_api_request = AsyncMock(
        side_effect=CopilotStudioApiError("boom", status_code=500)
    )
    with pytest.raises(ExceptionGroup):
        await _collect(
            AgentComponentExporter(lambda _: failing), ["https://a.crm.dynamics.com"]
        )


async def test_no_environments_yields_nothing() -> None:
    assert await _collect(AgentComponentExporter(MagicMock()), []) == []


async def test_get_resource_reads_single_component() -> None:
    client = MagicMock()
    client.send_api_request = AsyncMock(
        side_effect=[
            {"Detail": {"EnvironmentId": "env-a"}},
            {"botcomponentid": COMPONENT_ID},
        ]
    )
    item = await AgentComponentExporter(lambda _: client).get_resource(
        SingleAgentComponentOptions(
            environment_url="https://a.crm.dynamics.com", component_id=COMPONENT_ID
        )
    )
    assert item["__environment"] == {
        "EnvironmentId": "env-a",
        "id": "env-a",
        "displayName": None,
        "region": None,
        "type": None,
        "url": "https://a.crm.dynamics.com",
    }
    assert (
        client.send_api_request.await_args_list[1].args[0]
        == f"botcomponents({COMPONENT_ID})"
    )


async def test_get_resource_rejects_non_uuid_id() -> None:
    with pytest.raises(ValueError):
        await AgentComponentExporter(MagicMock()).get_resource(
            SingleAgentComponentOptions(
                environment_url="https://a.crm.dynamics.com",
                component_id="x)/../systemusers(",
            )
        )


def test_port_app_config_parses_component_kind_with_types() -> None:
    config = AzurePortAppConfig.parse_obj(
        {
            "resources": [
                {
                    "kind": "copilot-studio-agent-component",
                    "selector": {"query": "true", "componentTypes": [9, 0]},
                    "port": {
                        "entity": {
                            "mappings": {
                                "identifier": ".botcomponentid",
                                "blueprint": '"copilotStudioAgentComponent"',
                            }
                        }
                    },
                }
            ]
        }
    )
    resource = config.resources[0]
    assert isinstance(resource, AgentComponentResourceConfig)
    assert resource.selector.component_types == [9, 0]
    assert (
        "copilot-studio-agent-component"
        in ResourceKindsWithSpecialHandling.__members__.values()
    )


def test_query_params_select_includes_data() -> None:
    assert "data" in build_query_params([])["$select"].split(",")


def test_enrich_component_parses_yaml_and_keeps_raw_data() -> None:
    item = enrich_component(
        {
            "botcomponentid": "c1",
            "data": "kind: GptComponentMetadata\ninstructions: Be helpful\n",
        },
        {"id": "env-a"},
    )
    assert item["data"].startswith("kind: GptComponentMetadata")
    assert item["__data"] == {
        "kind": "GptComponentMetadata",
        "instructions": "Be helpful",
    }
    assert item["__environment"] == {"id": "env-a"}


@pytest.mark.parametrize(
    "raw", [None, "", "  ", "key: [unclosed", "- a\n- b\n", "just a string"]
)
def test_enrich_component_tolerates_missing_or_invalid_data(raw: Any) -> None:
    assert enrich_component({"botcomponentid": "c1", "data": raw}, {})["__data"] is None
