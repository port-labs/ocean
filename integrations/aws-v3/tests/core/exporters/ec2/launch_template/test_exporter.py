from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from botocore.exceptions import ClientError

from aws.core.exporters.ec2.launch_template.exporter import LaunchTemplateExporter
from aws.core.exporters.ec2.launch_template.models import (
    PaginatedLaunchTemplateRequest,
    SingleLaunchTemplateRequest,
)


def _proxy(mock_proxy_class: MagicMock) -> AsyncMock:
    proxy = AsyncMock()
    proxy.client = AsyncMock()
    proxy.get_paginator = MagicMock()
    mock_proxy_class.return_value.__aenter__.return_value = proxy
    return proxy


@pytest.mark.asyncio
@patch("aws.core.exporters.ec2.launch_template.exporter.ResourceInspector")
@patch("aws.core.exporters.ec2.launch_template.exporter.AioBaseClientProxy")
async def test_get_resource(
    proxy_class: MagicMock,
    inspector_class: MagicMock,
) -> None:
    proxy = _proxy(proxy_class)
    proxy.client.describe_launch_templates.return_value = {
        "LaunchTemplates": [{"LaunchTemplateId": "lt-123"}]
    }
    inspector = AsyncMock()
    inspector.inspect.return_value = [{"Properties": {"LaunchTemplateId": "lt-123"}}]
    inspector_class.return_value = inspector

    result = await LaunchTemplateExporter(AsyncMock()).get_resource(
        SingleLaunchTemplateRequest(
            launch_template_id="lt-123", region="us-east-1", account_id="123"
        )
    )

    assert result["Properties"]["LaunchTemplateId"] == "lt-123"
    proxy.client.describe_launch_templates.assert_awaited_once_with(
        LaunchTemplateIds=["lt-123"]
    )


@pytest.mark.asyncio
@patch("aws.core.exporters.ec2.launch_template.exporter.ResourceInspector")
@patch("aws.core.exporters.ec2.launch_template.exporter.AioBaseClientProxy")
async def test_get_paginated_resources(
    proxy_class: MagicMock,
    inspector_class: MagicMock,
) -> None:
    proxy = _proxy(proxy_class)

    async def pages() -> AsyncGenerator[list[dict[str, object]], None]:
        yield [{"LaunchTemplateId": "lt-1"}]
        yield [{"LaunchTemplateId": "lt-2"}]

    paginator = MagicMock()
    paginator.paginate.return_value = pages()
    proxy.get_paginator.return_value = paginator
    inspector = AsyncMock()
    inspector.inspect.side_effect = [
        [{"Properties": {"LaunchTemplateId": "lt-1"}}],
        [{"Properties": {"LaunchTemplateId": "lt-2"}}],
    ]
    inspector_class.return_value = inspector

    options = PaginatedLaunchTemplateRequest(region="us-east-1", account_id="123")
    result = [
        page
        async for page in LaunchTemplateExporter(AsyncMock()).get_paginated_resources(
            options
        )
    ]

    assert [
        item["Properties"]["LaunchTemplateId"] for page in result for item in page
    ] == ["lt-1", "lt-2"]


@pytest.mark.asyncio
@patch("aws.core.exporters.ec2.launch_template.exporter.AioBaseClientProxy")
async def test_get_resource_empty_response_raises(proxy_class: MagicMock) -> None:
    proxy = _proxy(proxy_class)
    proxy.client.describe_launch_templates.return_value = {"LaunchTemplates": []}

    with pytest.raises(ClientError) as error:
        await LaunchTemplateExporter(AsyncMock()).get_resource(
            SingleLaunchTemplateRequest(
                launch_template_id="lt-missing",
                region="us-east-1",
                account_id="123",
            )
        )

    assert (
        error.value.response["Error"]["Code"]
        == "InvalidLaunchTemplateId.NotFoundException"
    )
