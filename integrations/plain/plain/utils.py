from enum import StrEnum
from typing import Any

from loguru import logger
from pydantic import ValidationError

from plain.models import ThreadLinksConnection


class ObjectKind(StrEnum):
    ACCOUNT = "account"
    USER = "user"
    MACHINE_USER = "machine-user"
    CUSTOMER = "customer"
    THREAD = "thread"
    THREAD_MESSAGE = "thread-message"
    DISCUSSION = "discussion"
    DISCUSSION_MESSAGE = "discussion-message"


AI_DISCUSSION_CHANNEL_TYPES = frozenset(
    {
        "ThreadDiscussionCursorWorkspaceBackgroundAgentChannelDetails",
        "ThreadDiscussionAgentSessionChannelDetails",
    }
)


def is_ai_discussion(discussion: dict[str, Any] | None) -> bool:
    """True when the discussion is an AI/agent session rather than Slack/email."""
    if not isinstance(discussion, dict):
        return False
    details = discussion.get("channelDetails")
    if not isinstance(details, dict):
        return False
    return details.get("__typename") in AI_DISCUSSION_CHANNEL_TYPES


def get_nested(data: dict[str, Any] | None, path: str) -> Any:
    """Return the value at a dotted path, or None if any segment is missing."""
    current: Any = data
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def edges_to_nodes(connection: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Flatten a Relay connection's ``edges`` into a list of ``node`` dicts."""
    if not isinstance(connection, dict):
        return []

    edges = connection.get("edges")
    if not isinstance(edges, list):
        return []

    nodes: list[dict[str, Any]] = []
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        node = edge.get("node")
        if isinstance(node, dict):
            nodes.append(node)
    return nodes


# Value key per GraphQL ``AccountFieldValue`` member; ``dateValue`` is an object.
_VALUE_KEYS = {
    "AccountFieldStringValue": "stringValue",
    "AccountFieldNumberValue": "numberValue",
    "AccountFieldBooleanValue": "booleanValue",
    "AccountFieldStringArrayValue": "arrayValue",
    "AccountFieldDateTimeValue": "dateValue",
    "AccountFieldUserReferenceValue": "userReferenceValues",
    "AccountFieldAccountReferenceValue": "accountReferenceValues",
}


def _field_value(value: dict[str, Any]) -> Any:
    key = _VALUE_KEYS.get(str(value.get("__typename")))
    if key is None:
        return None
    raw = value.get(key)
    if key == "dateValue" and isinstance(raw, dict):
        return raw.get("iso8601")
    return raw


def flatten_thread_links(thread: dict[str, Any]) -> dict[str, Any]:
    """Replace the ``links`` connection on a thread with a plain list of links.

    The connection is validated against ``ThreadLinksConnection``; a malformed one
    is logged and yields no links instead of failing the sync. Only the first page
    of links is fetched, and a warning is logged when the thread has more.
    """
    raw_connection = thread.get("links")
    if raw_connection is None:
        return {**thread, "links": []}
    try:
        connection = ThreadLinksConnection.model_validate(raw_connection)
    except ValidationError as error:
        logger.warning(
            "Plain thread {} has an unexpected links payload; skipping its links: {}",
            thread.get("id"),
            error,
        )
        return {**thread, "links": []}

    links = [edge.node.model_dump() for edge in connection.edges]
    if connection.pageInfo.hasNextPage:
        logger.warning(
            "Plain thread {} has more links than were fetched; "
            "only the first {} are synced",
            thread.get("id"),
            len(links),
        )
    return {**thread, "links": links}


def flatten_account(
    account: dict[str, Any], field_ids: list[str] | None = None
) -> dict[str, Any]:
    """Replace ``accountFields`` with a ``fields`` object keyed by ``externalFieldId``.

    Fields come from the account's remote source (for example HubSpot) or the
    API. ``field_ids`` limits which keys are kept; ``None`` keeps all of them.
    If two sources send the same key, the last one wins.
    """
    fields: dict[str, Any] = {}
    for field in account.get("accountFields") or []:
        key = field.get("externalFieldId")
        if not key or (field_ids is not None and key not in field_ids):
            continue
        value = field.get("value") or {}
        if str(value.get("__typename")) not in _VALUE_KEYS:
            logger.debug(
                "Skipping Plain account field {} with unsupported value type {}",
                key,
                value.get("__typename"),
            )
            continue
        fields[key] = _field_value(value)
    flattened = {
        name: item for name, item in account.items() if name != "accountFields"
    }
    flattened["fields"] = fields
    return flattened
