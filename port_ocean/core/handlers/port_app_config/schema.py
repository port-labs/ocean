"""Pure builders for the PortAppConfig JSON schema and UI schema.

Shared by the ``ocean port-app-config schema`` CLI and the integration
definitions registry, so both produce byte-identical output.
"""

from __future__ import annotations

from typing import Any

from jsonref import replace_refs  # type: ignore[import-untyped]

from port_ocean.core.handlers.port_app_config.models import PortAppConfig, Selector
from port_ocean.core.handlers.port_app_config.validators import (
    validate_and_get_config_schema,
)


def _flatten_single_allof(obj: Any) -> Any:
    if isinstance(obj, list):
        return [_flatten_single_allof(x) for x in obj]
    if not isinstance(obj, dict):
        return obj
    out = {
        k: _flatten_single_allof(v) if isinstance(v, dict | list) else v
        for k, v in obj.items()
        if k != "allOf"
    }
    allof = obj.get("allOf")
    if isinstance(allof, list) and len(allof) == 1 and isinstance(allof[0], dict):
        return {**_flatten_single_allof(allof[0]), **out}
    if allof is not None:
        out["allOf"] = _flatten_single_allof(allof)
    return out


def _seal_selector_definitions(schema: dict[str, Any]) -> None:
    """Set ``additionalProperties: false`` on every Selector definition."""
    selector_names = {Selector.__name__}
    queue = list(Selector.__subclasses__())
    while queue:
        cls = queue.pop()
        selector_names.add(cls.__name__)
        queue.extend(cls.__subclasses__())
    for name in selector_names:
        if name in schema.get("definitions", {}):
            schema["definitions"][name]["additionalProperties"] = False


def _normalize_schema(result: dict[str, Any]) -> dict[str, Any]:
    """Normalize the UI schema: resolve $refs, drop definitions, flatten single allOf."""
    for kind_data in result.get("kinds", {}).values():
        selectors = kind_data.get("selectors")
        if not isinstance(selectors, dict):
            continue
        if "definitions" in selectors:
            kind_data["selectors"] = replace_refs(selectors, proxies=False)
            kind_data["selectors"].pop("definitions", None)
        kind_data["selectors"] = _flatten_single_allof(kind_data["selectors"])
    return result


def build_port_app_config_json_schema(
    config_class: type[PortAppConfig],
) -> dict[str, Any]:
    """Raw JSON Schema of the config class (validated first)."""
    validate_and_get_config_schema(config_class)
    result = config_class.schema()
    _seal_selector_definitions(result)
    return result


def build_port_app_config_ui_schema(
    config_class: type[PortAppConfig],
) -> dict[str, Any]:
    """UI-compatible schema with dereferenced selectors."""
    return _normalize_schema(validate_and_get_config_schema(config_class))
