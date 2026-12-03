from unittest.mock import AsyncMock

import pytest
from botocore.exceptions import ClientError

from aws.core.exporters.elasticloadbalancingv2.load_balancer.actions import (
    DescribeTagsAction,
)


@pytest.mark.asyncio
async def test_describe_tags_batches_and_preserves_order() -> None:
    client = AsyncMock()
    client.describe_tags.return_value = {
        "TagDescriptions": [
            {"ResourceArn": "arn:two", "Tags": [{"Key": "env", "Value": "prod"}]},
            {"ResourceArn": "arn:one", "Tags": []},
        ]
    }

    result = await DescribeTagsAction(client).execute(
        [{"LoadBalancerArn": "arn:one"}, {"LoadBalancerArn": "arn:two"}]
    )

    assert result == [
        {"Tags": []},
        {"Tags": [{"Key": "env", "Value": "prod"}]},
    ]
    client.describe_tags.assert_awaited_once_with(ResourceArns=["arn:one", "arn:two"])


@pytest.mark.asyncio
async def test_describe_tags_empty_input() -> None:
    client = AsyncMock()
    assert await DescribeTagsAction(client).execute([]) == []
    client.describe_tags.assert_not_awaited()


@pytest.mark.asyncio
async def test_describe_tags_recoverable_error_returns_empty_tags() -> None:
    client = AsyncMock()
    client.describe_tags.side_effect = ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "denied"}},
        "DescribeTags",
    )

    result = await DescribeTagsAction(client).execute([{"LoadBalancerArn": "arn:one"}])

    assert result == [{"Tags": []}]


@pytest.mark.asyncio
async def test_describe_tags_nonrecoverable_error_raises() -> None:
    client = AsyncMock()
    client.describe_tags.side_effect = ClientError(
        {"Error": {"Code": "InternalError", "Message": "failed"}},
        "DescribeTags",
    )

    with pytest.raises(ClientError):
        await DescribeTagsAction(client).execute([{"LoadBalancerArn": "arn:one"}])
