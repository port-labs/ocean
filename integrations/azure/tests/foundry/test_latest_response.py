from __future__ import annotations

from typing import Any

from azure_integration.foundry.helpers.latest_response import (
    attach_latest_response_from_invoke,
    conversation_id_on_response,
    index_latest_response,
)


def test_conversation_id_on_response() -> None:
    assert conversation_id_on_response({"conversation": {"id": "conv_1"}}) == "conv_1"
    assert conversation_id_on_response({}) is None


def test_index_keeps_first_newest_per_conversation() -> None:
    index: dict[str, dict[str, Any]] = {}
    index_latest_response(
        index,
        {
            "id": "resp_2",
            "status": "completed",
            "conversation": {"id": "conv_1"},
            "created_at": 2,
        },
    )
    index_latest_response(
        index,
        {
            "id": "resp_1",
            "status": "in_progress",
            "conversation": {"id": "conv_1"},
            "created_at": 1,
        },
    )
    assert index["conv_1"]["id"] == "resp_2"


def test_attach_latest_response_from_invoke_requires_status() -> None:
    conversation: dict[str, Any] = {"id": "conv_1"}
    attach_latest_response_from_invoke(
        conversation, response_body=None, response_id="resp_1"
    )
    assert "__latestResponse" not in conversation

    attach_latest_response_from_invoke(
        conversation,
        response_body={"id": "resp_1", "status": "in_progress"},
        response_id="resp_1",
    )
    assert conversation["__latestResponse"]["status"] == "in_progress"
