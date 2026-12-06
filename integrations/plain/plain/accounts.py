"""Helpers for Plain accounts: flattening synced account fields."""

from typing import Any

from loguru import logger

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
