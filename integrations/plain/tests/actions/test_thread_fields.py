from typing import Any

import pytest

from actions.exceptions import InvalidPlainActionInputError
from actions.thread_fields import build_field_values

SCHEMAS = {
    "name": {"key": "name", "type": "STRING", "enumValues": []},
    "severity": {"key": "severity", "type": "ENUM", "enumValues": ["low", "high"]},
    "escalated": {"key": "escalated", "type": "BOOL", "enumValues": []},
    "hours": {"key": "hours", "type": "NUMBER", "enumValues": []},
    "cost": {"key": "cost", "type": "CURRENCY", "enumValues": []},
    "due": {"key": "due", "type": "DATE", "enumValues": []},
}


def test_builds_typed_values() -> None:
    result = build_field_values(
        SCHEMAS,
        {
            "name": "x",
            "severity": "high",
            "escalated": "true",
            "hours": "2.5",
            "cost": 10,
            "due": "2026-12-01T10:00:00Z",
        },
    )
    assert result == [
        {"key": "name", "type": "STRING", "stringValue": "x"},
        {"key": "severity", "type": "ENUM", "stringValue": "high"},
        {"key": "escalated", "type": "BOOL", "booleanValue": True},
        {"key": "hours", "type": "NUMBER", "numberValue": 2.5},
        {"key": "cost", "type": "CURRENCY", "numberValue": 10.0},
        {"key": "due", "type": "DATE", "dateValue": "2026-12-01T10:00:00Z"},
    ]


@pytest.mark.parametrize(
    "fields,match",
    [
        ({"nope": 1}, "Unknown thread field key"),
        ({"severity": "mid"}, "must be one of"),
        ({"escalated": "maybe"}, "expects a boolean"),
        ({"hours": "abc"}, "expects a number"),
        ({"hours": True}, "expects a number"),
        ({"due": "tomorrow"}, "ISO 8601"),
        ({"name": None}, "no value"),
    ],
)
def test_rejects_invalid_values(fields: dict[str, Any], match: str) -> None:
    with pytest.raises(InvalidPlainActionInputError, match=match):
        build_field_values(SCHEMAS, fields)
