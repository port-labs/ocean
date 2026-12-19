from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from azure_integration.foundry.clients.http.foundry_client import FoundryHttpClient
from azure_integration.foundry.core.exporters.conversations_exporter import (
    ConversationsExporter,
)
from azure_integration.foundry.core.exporters.responses_exporter import (
    ResponsesExporter,
)
from azure_integration.foundry.core.options import (
    EndpointScope,
    EndpointScopedOptions,
    ListConversationsOptions,
)
from azure_integration.foundry.models.responses import Response

ENDPOINT = "https://proj.services.ai.azure.com/api/projects/p"
OPTIONS = ListConversationsOptions(
    project_endpoint=ENDPOINT,
    project_id="p",
    endpoint_scopes=[EndpointScope.PROJECT],
)


def test_include_latest_response_not_dumped_as_query_param() -> None:
    dumped = OPTIONS.model_dump(
        exclude=set(EndpointScopedOptions.model_fields),
        exclude_none=True,
    )
    assert OPTIONS.include_latest_response is True
    assert "include_latest_response" not in dumped


@pytest.mark.asyncio
async def test_attach_latest_response_populates_field() -> None:
    client = MagicMock()
    client.build_url.side_effect = lambda ep, path: f"{ep.rstrip('/')}/{path}"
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
    conversations = [{"id": "conv_1", "__foundryAgentId": "agent-a"}]

    await ConversationsExporter(client)._attach_latest(conversations, OPTIONS, None)

    latest = conversations[0].get("__latestResponse")
    assert isinstance(latest, dict)
    assert latest["status"] == "in_progress"
    assert latest["created_at"] == "2025-03-13T21:06:40Z"
    client.send_api_request.assert_awaited_once()
    assert client.send_api_request.await_args.args[0].endswith(
        "agents/agent-a/endpoint/protocols/openai/responses"
    )
    assert client.send_api_request.await_args.kwargs["params"] == {
        "conversation_id": "conv_1",
        "order": "desc",
        "limit": 1,
    }


@pytest.mark.asyncio
async def test_attach_latest_uses_project_store_without_agent_id() -> None:
    client = MagicMock()
    client.build_url.side_effect = lambda ep, path: f"{ep.rstrip('/')}/{path}"
    client.send_api_request = AsyncMock(
        return_value={"data": [{"id": "resp_p", "status": "completed"}]}
    )
    client.items_from_payload = FoundryHttpClient.items_from_payload
    conversations: list[dict[str, Any]] = [{"id": "conv_p"}]

    await ConversationsExporter(client)._attach_latest(conversations, OPTIONS, None)

    latest = conversations[0].get("__latestResponse")
    assert isinstance(latest, dict)
    assert latest["id"] == "resp_p"
    assert client.send_api_request.await_args.args[0].endswith("openai/v1/responses")


@pytest.mark.asyncio
async def test_attach_latest_skips_empty_list_and_missing_id() -> None:
    client = MagicMock()
    client.send_api_request = AsyncMock(return_value={"data": []})
    client.items_from_payload = FoundryHttpClient.items_from_payload
    exporter = ConversationsExporter(client)

    empty_list = [{"id": "conv_1", "__foundryAgentId": "agent-a"}]
    await exporter._attach_latest(empty_list, OPTIONS, None)
    assert "__latestResponse" not in empty_list[0]

    no_id = [{"object": "conversation"}]
    await exporter._attach_latest(no_id, OPTIONS, None)
    client.send_api_request.assert_awaited_once()


@pytest.mark.asyncio
async def test_index_picks_newest_created_at() -> None:
    exporter = ConversationsExporter(MagicMock())
    pages = [
        [
            {
                "id": "resp_old",
                "status": "completed",
                "conversation": {"id": "conv_1"},
                "created_at": 1,
            }
        ],
        [
            {
                "id": "resp_new",
                "status": "in_progress",
                "conversation": {"id": "conv_1"},
                "created_at": 10,
            }
        ],
    ]

    async def fake_pages(
        *_args: Any, **_kwargs: Any
    ) -> AsyncIterator[list[dict[str, Any]]]:
        for page in pages:
            yield page

    with patch.object(ResponsesExporter, "iter_response_pages", fake_pages):
        index = await exporter._index_latest_responses(OPTIONS)

    assert index["conv_1"].id == "resp_new"


@pytest.mark.asyncio
async def test_index_skips_malformed_response_rows() -> None:
    exporter = ConversationsExporter(MagicMock())
    pages: list[list[dict[str, Any]]] = [
        [
            {"id": "resp_bad", "conversation": {"missing": "id"}, "created_at": []},
            {
                "id": "resp_ok",
                "status": "completed",
                "conversation": {"id": "conv_1"},
                "created_at": 10,
            },
        ]
    ]

    async def fake_pages(
        *_args: Any, **_kwargs: Any
    ) -> AsyncIterator[list[dict[str, Any]]]:
        for page in pages:
            yield page

    with patch.object(ResponsesExporter, "iter_response_pages", fake_pages):
        index = await exporter._index_latest_responses(OPTIONS)

    assert index["conv_1"].id == "resp_ok"


@pytest.mark.asyncio
async def test_attach_from_index() -> None:
    conversations = [{"id": "conv_a"}, {"id": "conv_b"}]
    index = {
        "conv_a": Response.model_validate(
            {"id": "resp_new", "status": "completed", "created_at": 1741900000}
        )
    }
    await ConversationsExporter(MagicMock())._attach_latest(
        conversations, OPTIONS, index
    )
    latest = conversations[0].get("__latestResponse")
    assert isinstance(latest, dict)
    assert latest["status"] == "completed"
    assert "__latestResponse" not in conversations[1]
