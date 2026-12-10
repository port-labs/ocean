from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from azure_integration.copilot_studio.core.exporters.environment import (
    EnvironmentExporter,
)
from azure_integration.copilot_studio.core.exporters.environment.options import (
    ListEnvironmentsOptions,
)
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


async def test_configured_urls_skip_unreachable_envs() -> None:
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
        EnvironmentExporter(clients.__getitem__),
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
        }
    ]


async def test_configured_urls_raise_non_access_errors() -> None:
    failing = MagicMock()
    failing.send_api_request = AsyncMock(
        side_effect=CopilotStudioApiError("boom", status_code=500)
    )
    with pytest.raises(CopilotStudioApiError):
        await _collect(
            EnvironmentExporter(lambda _: failing),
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


async def test_missing_detail_yields_empty_environment() -> None:
    client = MagicMock()
    client.send_api_request = AsyncMock(return_value={})
    items = await _collect(
        EnvironmentExporter(lambda _: client), ["https://A.crm.dynamics.com/"]
    )
    assert items == [
        {
            "id": None,
            "displayName": None,
            "type": None,
            "region": None,
            "url": "https://a.crm.dynamics.com",
        }
    ]
