from unittest.mock import AsyncMock

import pytest

from aws.core.exporters.dynamodb.table.actions import (
    DynamoDBTableActionInput,
    DynamoDBTableActionsMap,
    GetTableTimeToLiveAction,
    TableIdentifier,
)
from aws.core.interfaces.action import Action


def _input(*names: str) -> DynamoDBTableActionInput:
    return DynamoDBTableActionInput(
        items=[
            TableIdentifier(
                table_name=name,
                table_arn=f"arn:aws:dynamodb:us-east-1:123456789012:table/{name}",
            )
            for name in names
        ],
        region="us-east-1",
        account_id="123456789012",
    )


class TestGetTableTimeToLiveAction:
    @pytest.fixture
    def mock_client(self) -> AsyncMock:
        return AsyncMock()

    @pytest.fixture
    def action(self, mock_client: AsyncMock) -> GetTableTimeToLiveAction:
        return GetTableTimeToLiveAction(mock_client)

    def test_inheritance(self, action: GetTableTimeToLiveAction) -> None:
        assert isinstance(action, Action)

    def test_registered_as_option(self) -> None:
        assert GetTableTimeToLiveAction in DynamoDBTableActionsMap.options

    @pytest.mark.asyncio
    async def test_enabled_table_returns_status_and_attribute(
        self, action: GetTableTimeToLiveAction, mock_client: AsyncMock
    ) -> None:
        mock_client.describe_time_to_live.return_value = {
            "TimeToLiveDescription": {
                "TimeToLiveStatus": "ENABLED",
                "AttributeName": "expires_at",
            }
        }

        result = await action.execute(_input("orders"))

        mock_client.describe_time_to_live.assert_awaited_once_with(TableName="orders")
        assert result == [
            {
                "TimeToLiveSpecification": {
                    "Enabled": True,
                    "AttributeName": "expires_at",
                }
            }
        ]

    @pytest.mark.asyncio
    async def test_disabled_table_returns_enabled_false_without_attribute(
        self, action: GetTableTimeToLiveAction, mock_client: AsyncMock
    ) -> None:
        mock_client.describe_time_to_live.return_value = {
            "TimeToLiveDescription": {"TimeToLiveStatus": "DISABLED"}
        }

        result = await action.execute(_input("sessions"))

        assert result == [
            {"TimeToLiveSpecification": {"Enabled": False, "AttributeName": None}}
        ]

    @pytest.mark.asyncio
    async def test_enabling_status_counts_as_enabled(
        self, action: GetTableTimeToLiveAction, mock_client: AsyncMock
    ) -> None:
        mock_client.describe_time_to_live.return_value = {
            "TimeToLiveDescription": {
                "TimeToLiveStatus": "ENABLING",
                "AttributeName": "ttl",
            }
        }

        result = await action.execute(_input("events"))

        assert result[0]["TimeToLiveSpecification"]["Enabled"] is True

    @pytest.mark.asyncio
    async def test_one_table_per_call_keeps_order(
        self, action: GetTableTimeToLiveAction, mock_client: AsyncMock
    ) -> None:
        mock_client.describe_time_to_live.side_effect = [
            {
                "TimeToLiveDescription": {
                    "TimeToLiveStatus": "ENABLED",
                    "AttributeName": "a",
                }
            },
            {"TimeToLiveDescription": {"TimeToLiveStatus": "DISABLED"}},
        ]

        result = await action.execute(_input("first", "second"))

        assert [r["TimeToLiveSpecification"]["Enabled"] for r in result] == [
            True,
            False,
        ]

    @pytest.mark.asyncio
    async def test_missing_description_is_treated_as_disabled(
        self, action: GetTableTimeToLiveAction, mock_client: AsyncMock
    ) -> None:
        mock_client.describe_time_to_live.return_value = {}

        result = await action.execute(_input("orphan"))

        assert result == [
            {"TimeToLiveSpecification": {"Enabled": False, "AttributeName": None}}
        ]
