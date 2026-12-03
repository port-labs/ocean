from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from botocore.exceptions import ClientError

from aws.core.exporters.autoscaling.group.exporter import AutoScalingGroupExporter
from aws.core.exporters.autoscaling.group.models import (
    AutoScalingGroup,
    AutoScalingGroupProperties,
    PaginatedAutoScalingGroupRequest,
    SingleAutoScalingGroupRequest,
)


def _proxy(mock_proxy_class: MagicMock) -> tuple[AsyncMock, AsyncMock]:
    proxy = AsyncMock()
    proxy.client = AsyncMock()
    proxy.get_paginator = MagicMock()
    mock_proxy_class.return_value.__aenter__.return_value = proxy
    return proxy, proxy.client


@pytest.mark.asyncio
@patch("aws.core.exporters.autoscaling.group.exporter.ResourceInspector")
@patch("aws.core.exporters.autoscaling.group.exporter.AioBaseClientProxy")
async def test_get_resource(
    proxy_class: MagicMock,
    inspector_class: MagicMock,
) -> None:
    proxy, client = _proxy(proxy_class)
    client.describe_auto_scaling_groups.return_value = {
        "AutoScalingGroups": [{"AutoScalingGroupName": "web"}]
    }
    inspector = AsyncMock()
    inspector.inspect.return_value = [{"Type": "AWS::AutoScaling::AutoScalingGroup"}]
    inspector_class.return_value = inspector

    result = await AutoScalingGroupExporter(AsyncMock()).get_resource(
        SingleAutoScalingGroupRequest(
            auto_scaling_group_name="web", region="us-east-1", account_id="123"
        )
    )

    assert result["Type"] == "AWS::AutoScaling::AutoScalingGroup"
    client.describe_auto_scaling_groups.assert_awaited_once_with(
        AutoScalingGroupNames=["web"]
    )


@pytest.mark.asyncio
@patch("aws.core.exporters.autoscaling.group.exporter.ResourceInspector")
@patch("aws.core.exporters.autoscaling.group.exporter.AioBaseClientProxy")
async def test_get_paginated_resources_handles_multiple_pages_and_empty_page(
    proxy_class: MagicMock,
    inspector_class: MagicMock,
) -> None:
    proxy, _ = _proxy(proxy_class)

    async def pages() -> AsyncGenerator[list[dict[str, object]], None]:
        yield [{"AutoScalingGroupName": "one"}]
        yield []

    paginator = MagicMock()
    paginator.paginate.return_value = pages()
    proxy.get_paginator.return_value = paginator
    inspector = AsyncMock()
    inspector.inspect.side_effect = [[{"Properties": {"AutoScalingGroupName": "one"}}]]
    inspector_class.return_value = inspector

    options = PaginatedAutoScalingGroupRequest(region="us-east-1", account_id="123")
    pages_result = [
        page
        async for page in AutoScalingGroupExporter(AsyncMock()).get_paginated_resources(
            options
        )
    ]

    assert pages_result == [[{"Properties": {"AutoScalingGroupName": "one"}}], []]
    proxy.get_paginator.assert_called_once_with(
        "describe_auto_scaling_groups", "AutoScalingGroups"
    )


def test_model_accepts_aws_fields() -> None:
    model = AutoScalingGroup(
        Properties=AutoScalingGroupProperties(
            AutoScalingGroupName="web",
            DesiredCapacity=2,
            VPCZoneIdentifier="subnet-123,subnet-456",
        )
    )
    assert model.Type == "AWS::AutoScaling::AutoScalingGroup"
    assert model.Properties.VPCZoneIdentifier == "subnet-123,subnet-456"


@pytest.mark.asyncio
@patch("aws.core.exporters.autoscaling.group.exporter.AioBaseClientProxy")
async def test_get_resource_empty_response_raises(proxy_class: MagicMock) -> None:
    _, client = _proxy(proxy_class)
    client.describe_auto_scaling_groups.return_value = {"AutoScalingGroups": []}

    with pytest.raises(ClientError) as error:
        await AutoScalingGroupExporter(AsyncMock()).get_resource(
            SingleAutoScalingGroupRequest(
                auto_scaling_group_name="missing",
                region="us-east-1",
                account_id="123",
            )
        )

    assert error.value.response["Error"]["Code"] == "ValidationError"
