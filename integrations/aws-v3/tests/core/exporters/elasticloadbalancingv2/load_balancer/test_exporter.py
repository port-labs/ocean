from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from botocore.exceptions import ClientError

from aws.core.exporters.elasticloadbalancingv2.load_balancer.exporter import (
    ElasticLoadBalancingV2Exporter,
)
from aws.core.exporters.elasticloadbalancingv2.load_balancer.models import (
    PaginatedLoadBalancerRequest,
    SingleLoadBalancerRequest,
)


def _proxy(mock_proxy_class: MagicMock) -> AsyncMock:
    proxy = AsyncMock()
    proxy.client = AsyncMock()
    proxy.get_paginator = MagicMock()
    mock_proxy_class.return_value.__aenter__.return_value = proxy
    return proxy


@pytest.mark.asyncio
@patch(
    "aws.core.exporters.elasticloadbalancingv2.load_balancer.exporter.ResourceInspector"
)
@patch(
    "aws.core.exporters.elasticloadbalancingv2.load_balancer.exporter.AioBaseClientProxy"
)
async def test_get_resource_uses_elbv2_and_tags(
    proxy_class: MagicMock,
    inspector_class: MagicMock,
) -> None:
    proxy = _proxy(proxy_class)
    proxy.client.describe_load_balancers.return_value = {
        "LoadBalancers": [{"LoadBalancerArn": "arn:lb", "LoadBalancerName": "web"}]
    }
    inspector = AsyncMock()
    inspector.inspect.return_value = [{"Properties": {"LoadBalancerArn": "arn:lb"}}]
    inspector_class.return_value = inspector

    session = AsyncMock()
    result = await ElasticLoadBalancingV2Exporter(session).get_resource(
        SingleLoadBalancerRequest(
            load_balancer_arn="arn:lb", region="us-east-1", account_id="123"
        )
    )

    assert result["Properties"]["LoadBalancerArn"] == "arn:lb"
    proxy_class.assert_called_once_with(session, "us-east-1", "elbv2")
    proxy.client.describe_load_balancers.assert_awaited_once_with(
        LoadBalancerArns=["arn:lb"]
    )
    inspector.inspect.assert_awaited_once()


@pytest.mark.asyncio
@patch(
    "aws.core.exporters.elasticloadbalancingv2.load_balancer.exporter.ResourceInspector"
)
@patch(
    "aws.core.exporters.elasticloadbalancingv2.load_balancer.exporter.AioBaseClientProxy"
)
async def test_get_resource_empty_response_raises_not_found(
    proxy_class: MagicMock,
    inspector_class: MagicMock,
) -> None:
    proxy = _proxy(proxy_class)
    proxy.client.describe_load_balancers.return_value = {"LoadBalancers": []}

    with pytest.raises(ClientError) as error:
        await ElasticLoadBalancingV2Exporter(AsyncMock()).get_resource(
            SingleLoadBalancerRequest(
                load_balancer_arn="arn:missing", region="us-east-1", account_id="123"
            )
        )

    assert error.value.response["Error"]["Code"] == "LoadBalancerNotFound"
    inspector_class.assert_not_called()


@pytest.mark.asyncio
@patch(
    "aws.core.exporters.elasticloadbalancingv2.load_balancer.exporter.ResourceInspector"
)
@patch(
    "aws.core.exporters.elasticloadbalancingv2.load_balancer.exporter.AioBaseClientProxy"
)
async def test_get_paginated_resources_handles_empty_page(
    proxy_class: MagicMock,
    inspector_class: MagicMock,
) -> None:
    proxy = _proxy(proxy_class)

    async def pages() -> AsyncGenerator[list[dict[str, object]], None]:
        yield []

    paginator = MagicMock()
    paginator.paginate.return_value = pages()
    proxy.get_paginator.return_value = paginator

    options = PaginatedLoadBalancerRequest(region="us-east-1", account_id="123")
    result = [
        page
        async for page in ElasticLoadBalancingV2Exporter(
            AsyncMock()
        ).get_paginated_resources(options)
    ]

    assert result == [[]]
    inspector_class.assert_called_once()
