from __future__ import annotations

from typing import Any

from azure_integration.foundry.helpers.utils import normalize_foundry_item_timestamps


def conversation_id_on_response(item: dict[str, Any]) -> str | None:
    conversation = item.get("conversation")
    if not isinstance(conversation, dict):
        return None
    conversation_id = conversation.get("id")
    if not conversation_id:
        return None
    return str(conversation_id)


def latest_response_snapshot(response: dict[str, Any]) -> dict[str, Any]:
    """Copy of a response object suitable for ``__latestResponse`` on conversation raw."""
    snapshot = dict(response)
    normalize_foundry_item_timestamps(snapshot)
    return snapshot


def index_latest_response(
    index: dict[str, dict[str, Any]], item: dict[str, Any]
) -> None:
    """Keep the first (newest) response per conversation when pages are ``order=desc``."""
    conversation_id = conversation_id_on_response(item)
    if conversation_id is None or conversation_id in index:
        return
    index[conversation_id] = latest_response_snapshot(item)


def attach_latest_response_from_invoke(
    conversation: dict[str, Any],
    *,
    response_body: dict[str, Any] | None,
    response_id: str,
) -> None:
    """Set ``__latestResponse`` from the invoke run's response when the body is populated."""
    if not isinstance(response_body, dict):
        return
    body = dict(response_body)
    body.setdefault("id", response_id)
    if not body.get("status"):
        return
    conversation["__latestResponse"] = latest_response_snapshot(body)
