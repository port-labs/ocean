"""Convert plain ``{key: value}`` field input into typed Plain field inputs."""

from datetime import datetime
from typing import Any

from port_ocean.exceptions.execution_manager import InvalidActionParametersError

from plain.models import ThreadFieldSchema

_TRUE = {"true", "1", "yes"}
_FALSE = {"false", "0", "no"}


def _to_bool(key: str, value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in _TRUE | _FALSE:
        return value.strip().lower() in _TRUE
    raise InvalidActionParametersError(f"Thread field '{key}' expects a boolean")


def _to_number(key: str, value: Any) -> float:
    if isinstance(value, bool):
        raise InvalidActionParametersError(f"Thread field '{key}' expects a number")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            pass
    raise InvalidActionParametersError(f"Thread field '{key}' expects a number")


def _to_date(key: str, value: Any) -> str:
    if isinstance(value, str):
        try:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            pass
        else:
            return value
    raise InvalidActionParametersError(
        f"Thread field '{key}' expects an ISO 8601 date/time string"
    )


def build_field_values(
    schemas: dict[str, ThreadFieldSchema], fields: dict[str, Any]
) -> list[dict[str, Any]]:
    """Return ``[{key, type, <typed value>}]`` using each field's Plain schema."""
    unknown = sorted(key for key in fields if key not in schemas)
    if unknown:
        raise InvalidActionParametersError(
            "Unknown thread field key(s): "
            + ", ".join(unknown)
            + ". Available keys: "
            + (", ".join(sorted(schemas)) or "none")
        )

    result: list[dict[str, Any]] = []
    for key, value in fields.items():
        schema = schemas[key]
        field_type = schema.type
        if value is None:
            raise InvalidActionParametersError(
                f"Thread field '{key}' has no value; clearing fields is not supported"
            )
        entry: dict[str, Any] = {"key": key, "type": field_type}
        if field_type == "STRING":
            entry["stringValue"] = str(value)
        elif field_type == "ENUM":
            allowed = schema.enumValues
            if str(value) not in allowed:
                raise InvalidActionParametersError(
                    f"Thread field '{key}' must be one of: {', '.join(allowed)}"
                )
            entry["stringValue"] = str(value)
        elif field_type == "BOOL":
            entry["booleanValue"] = _to_bool(key, value)
        elif field_type in ("NUMBER", "CURRENCY"):
            entry["numberValue"] = _to_number(key, value)
        elif field_type == "DATE":
            entry["dateValue"] = _to_date(key, value)
        else:
            raise InvalidActionParametersError(
                f"Thread field '{key}' has unsupported type {field_type}"
            )
        result.append(entry)
    return result
