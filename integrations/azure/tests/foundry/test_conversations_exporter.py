from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from azure_integration.foundry.clients.http.foundry_client import FoundryHttpClient
from azure_integration.foundry.core.exporters.conversations_exporter import (
    ConversationsExporter,
)


@pytest.mark.asyncio
async def test_attach_latest_response_populates_field() -> None:
    client = MagicMock()
    client.send_api_request = AsyncMock(
        return_value={
            "data": [
                {
                    "id": "resp_1",
                    "status": "in_progress",
                    "created_at": 1741900000,
                }
            ]
        }
    )
    client.items_from_payload = FoundryHttpClient.items_from_payload
    exporter = ConversationsExporter(client)
    conversations = [{"id": "conv_1"}]

    await exporter._attach_latest_responses_per_conversation(
        "https://proj.services.ai.azure.com/api/projects/p", conversations
    )

    latest = conversations[0].get("__latestResponse")
    assert isinstance(latest, dict)
    assert latest["status"] == "in_progress"
    assert latest["created_at"] == "2025-03-13T21:06:40Z"
    client.send_api_request.assert_awaited_once()
    params = client.send_api_request.await_args.kwargs["params"]
    assert params == {
        "conversation_id": "conv_1",
        "order": "desc",
        "limit": 1,
    }


@pytest.mark.asyncio
async def test_attach_latest_response_skips_when_list_empty() -> None:
    client = MagicMock()
    client.send_api_request = AsyncMock(return_value={"data": []})
    client.items_from_payload = FoundryHttpClient.items_from_payload
    exporter = ConversationsExporter(client)
    conversations = [{"id": "conv_1"}]

    await exporter._attach_latest_responses_per_conversation(
        "https://example/projects/p", conversations
    )

    assert "__latestResponse" not in conversations[0]


@pytest.mark.asyncio
async def test_attach_latest_from_index() -> None:
    client = MagicMock()
    exporter = ConversationsExporter(client)
    index = {
        "conv_a": {"id": "resp_new", "status": "completed", "created_at": 1741900000}
    }
    conversations = [{"id": "conv_a"}, {"id": "conv_b"}]
    exporter._attach_latest_from_index(conversations, index)
    latest = conversations[0].get("__latestResponse")
    assert isinstance(latest, dict)
    assert latest["status"] == "completed"
    assert "__latestResponse" not in conversations[1]


@pytest.mark.asyncio
async def test_fetch_latest_response_returns_none_without_id() -> None:
    client = MagicMock()
    exporter = ConversationsExporter(client)
    conversations = [{"object": "conversation"}]

    await exporter._attach_latest_responses_per_conversation(
        "https://example/projects/p", conversations
    )

    client.send_api_request.assert_not_called()
