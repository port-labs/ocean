import pytest

from azure_integration.exporters.subscription import SubscriptionExporter
from azure_integration.clients.base import AbstractAzureClient, AzureRequest
from typing import Any
from collections.abc import AsyncGenerator
from azure_integration.options import SubscriptionExporterOptions


class _FakeClient(AbstractAzureClient):
    def __init__(self) -> None:  # noqa: D401
        pass

    async def make_request(self, request: AzureRequest) -> dict[str, Any]:
        raise NotImplementedError

    async def make_paginated_request(
        self, request: AzureRequest
    ) -> AsyncGenerator[list[dict[str, Any]], None]:
        yield [{"subscriptionId": "sub-1"}, {"subscriptionId": "sub-2"}]


@pytest.mark.asyncio
async def test_subscription_exporter_streams_subscriptions() -> None:
    exporter = SubscriptionExporter(client=_FakeClient())

    results: list[list[dict[str, Any]]] = []
    async for chunk in exporter.get_paginated_resources(
        SubscriptionExporterOptions(api_version="2022-12-01")
    ):
        results.append(chunk)

    assert results == [[{"subscriptionId": "sub-1"}, {"subscriptionId": "sub-2"}]]
