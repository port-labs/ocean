from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from azure_integration.copilot_studio.core.exporters.environment_exporter import (
    EnvironmentExporter,
)
from azure_integration.copilot_studio.core.options import ListEnvironmentsOptions
from azure_integration.copilot_studio.helpers.exceptions import CopilotStudioApiError
from azure_integration.copilot_studio.kinds import EnvironmentResourceConfig
from azure_integration.overrides import AzurePortAppConfig
from azure_integration.utils import ResourceKindsWithSpecialHandling


async def _collect(exporter: EnvironmentExporter, urls: list[str]) -> list[Any]:
    return [
        item
        async for batch in exporter.get_resources(
            ListEnvironmentsOptions(environment_urls=urls)
        )
        for item in batch
    ]


def _power_platform(pages: list[list[dict[str, Any]]]) -> MagicMock:
    client = MagicMock()

    async def paginate(*_: Any, **__: Any) -> Any:
        for page in pages:
            yield page

    client.send_paginated_request = MagicMock(side_effect=paginate)
    return client


async def test_discovery_keeps_only_environments_with_dataverse() -> None:
    client = _power_platform(
        [
            [
                {
                    "id": "env-1",
                    "displayName": "Prod",
                    "type": "Production",
                    "azureRegion": "westus",
                    "dataverseOrganizationUrl": "https://Prod.crm.dynamics.com/",
                },
                {"id": "env-2", "displayName": "No Dataverse"},
            ]
        ]
    )
    factory = MagicMock()
    items = await _collect(EnvironmentExporter(client, factory), [])

    assert [i["id"] for i in items] == ["env-1"]
    assert items[0]["url"] == "https://prod.crm.dynamics.com"
    assert items[0]["region"] == "westus"
    assert items[0]["source"] == "discovery"
    factory.assert_not_called()
    _, kwargs = client.send_paginated_request.call_args
    assert kwargs["params"]["api-version"]


async def test_configured_urls_skip_discovery_and_unreachable_envs() -> None:
    client = _power_platform([])
    ok = MagicMock()
    ok.send_api_request = AsyncMock(
        return_value={
            "Detail": {
                "EnvironmentId": "env-a",
                "FriendlyName": "Contoso",
                "Geo": "NA",
            }
        }
    )
    denied = MagicMock()
    denied.send_api_request = AsyncMock(
        side_effect=CopilotStudioApiError("nope", status_code=403)
    )
    clients = {"https://a.crm.dynamics.com": ok, "https://b.crm.dynamics.com": denied}

    items = await _collect(
        EnvironmentExporter(client, clients.__getitem__),
        ["https://a.crm.dynamics.com", "https://b.crm.dynamics.com"],
    )

    assert items == [
        {
            "EnvironmentId": "env-a",
            "FriendlyName": "Contoso",
            "Geo": "NA",
            "id": "env-a",
            "displayName": "Contoso",
            "type": None,
            "region": "NA",
            "url": "https://a.crm.dynamics.com",
            "source": "configured",
        }
    ]
    client.send_paginated_request.assert_not_called()


async def test_configured_urls_raise_non_access_errors() -> None:
    failing = MagicMock()
    failing.send_api_request = AsyncMock(
        side_effect=CopilotStudioApiError("boom", status_code=500)
    )
    with pytest.raises(CopilotStudioApiError):
        await _collect(
            EnvironmentExporter(_power_platform([]), lambda _: failing),
            ["https://a.crm.dynamics.com"],
        )


def test_port_app_config_parses_environment_kind() -> None:
    config = AzurePortAppConfig.parse_obj(
        {
            "resources": [
                {
                    "kind": "copilot-studio-environment",
                    "selector": {"query": "true"},
                    "port": {
                        "entity": {
                            "mappings": {
                                "identifier": ".id",
                                "blueprint": '"copilotStudioEnvironment"',
                            }
                        }
                    },
                }
            ]
        }
    )
    assert isinstance(config.resources[0], EnvironmentResourceConfig)
    assert (
        "copilot-studio-environment"
        in ResourceKindsWithSpecialHandling.__members__.values()
    )
