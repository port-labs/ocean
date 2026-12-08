from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from azure_integration.copilot_studio.clients import client_factory
from azure_integration.copilot_studio.clients.auth.token_provider import (
    AzureTokenProvider,
)
from azure_integration.copilot_studio.clients.http.base_client import (
    CopilotStudioHttpClient,
)
from azure_integration.copilot_studio.helpers.exceptions import CopilotStudioApiError


def _response(status: int, payload: Any = None) -> httpx.Response:
    request = httpx.Request("GET", "https://example.com")
    if payload is None:
        return httpx.Response(status, request=request)
    return httpx.Response(status, json=payload, request=request)


def _token_provider() -> MagicMock:
    provider = MagicMock(spec=AzureTokenProvider)
    provider.authorization_headers = AsyncMock(
        return_value={"Authorization": "Bearer t"}
    )
    return provider


def _client(
    responses: list[httpx.Response],
) -> tuple[CopilotStudioHttpClient, AsyncMock]:
    provider = _token_provider()
    client = CopilotStudioHttpClient(
        "https://org.crm.dynamics.com/api/data/v9.2/",
        "https://org.crm.dynamics.com/.default",
        provider,
        default_headers={"OData-Version": "4.0"},
    )
    request = AsyncMock(side_effect=responses)
    client._http = MagicMock(request=request)
    return client, request


@pytest.fixture(autouse=True)
async def reset_factory() -> Any:
    yield
    await client_factory.clear_client_cache()


async def test_token_provider_requests_given_scope_and_closes_credential() -> None:
    credential = MagicMock()
    credential.get_token = AsyncMock(return_value=MagicMock(token="abc"))
    credential.close = AsyncMock()
    with patch(
        "azure_integration.copilot_studio.clients.auth.token_provider.DefaultAzureCredential",
        return_value=credential,
    ):
        provider = AzureTokenProvider()
        headers = await provider.authorization_headers("https://x/.default")
        await provider.close()
    assert headers == {"Authorization": "Bearer abc"}
    credential.get_token.assert_awaited_once_with("https://x/.default")
    credential.close.assert_awaited_once()


async def test_send_api_request_sends_auth_and_default_headers() -> None:
    client, request = _client([_response(200, {"a": 1})])
    assert await client.send_api_request("bots") == {"a": 1}
    method, url = request.call_args.args
    headers = request.call_args.kwargs["headers"]
    assert (method, url) == ("GET", "https://org.crm.dynamics.com/api/data/v9.2/bots")
    assert headers["Authorization"] == "Bearer t"
    assert headers["OData-Version"] == "4.0"


async def test_send_api_request_raises_with_status_code() -> None:
    client, _ = _client([_response(403, {"error": "denied"})])
    with pytest.raises(CopilotStudioApiError) as exc:
        await client.send_api_request("bots")
    assert exc.value.status_code == 403
    assert exc.value.is_access_error


async def test_send_paginated_request_follows_odata_next_link() -> None:
    next_link = "https://org.crm.dynamics.com/api/data/v9.2/bots?$skiptoken=2"
    client, request = _client(
        [
            _response(200, {"value": [{"id": 1}], "@odata.nextLink": next_link}),
            _response(200, {"value": [{"id": 2}]}),
        ]
    )
    batches = [
        b async for b in client.send_paginated_request("bots", params={"$top": 1})
    ]
    assert batches == [[{"id": 1}], [{"id": 2}]]
    second = request.call_args_list[1]
    assert second.args[1] == next_link
    assert second.kwargs["params"] is None


def test_dataverse_clients_are_cached_per_normalized_environment() -> None:
    a = client_factory.get_dataverse_client("https://Org.crm.dynamics.com/")
    b = client_factory.get_dataverse_client("https://org.crm.dynamics.com")
    c = client_factory.get_dataverse_client("https://other.crm.dynamics.com")
    assert a is b and a is not c
    assert a.scope == "https://org.crm.dynamics.com/.default"
    assert a.base_url == "https://org.crm.dynamics.com/api/data/v9.2"


def _patch_config(config: dict[str, Any]) -> Any:
    return patch.object(client_factory, "ocean", MagicMock(integration_config=config))


def test_power_platform_client_uses_default_host_and_scope() -> None:
    with _patch_config({}):
        client = client_factory.get_power_platform_client()
    assert client.base_url == "https://api.powerplatform.com"
    assert client.scope == "https://api.powerplatform.com/.default"


def test_power_platform_client_uses_configured_host() -> None:
    with _patch_config(
        {"power_platform_api_host": "https://api.gov.powerplatform.us/"}
    ):
        client = client_factory.get_power_platform_client()
    assert client.base_url == "https://api.gov.powerplatform.us"


def test_configured_environment_urls_are_normalized() -> None:
    config = {"copilot_studio_environment_urls": ["https://Org.crm.dynamics.com/", ""]}
    with _patch_config(config):
        assert client_factory.get_configured_environment_urls() == [
            "https://org.crm.dynamics.com"
        ]
