"""Pure builders of the integration definitions.

Each builder takes the integration class and the integration directory (the one
that holds ``.port/``) and returns the definition as a JSON-serialisable dict,
or ``None`` when the integration has nothing to publish for that definition.
Builders do no network access and write no files: the CLI writes their result
to disk and the runtime publisher sends it to Port.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import tomli

from port_ocean.core.handlers.actions.action_input import JQ_OBJECT_FORMAT
from port_ocean.core.handlers.port_app_config.schema import (
    build_port_app_config_json_schema,
    build_port_app_config_ui_schema,
)
from port_ocean.core.integrations.base import BaseIntegration
from port_ocean.utils.misc import get_spec_file


def read_pyproject_identity(path: Path) -> tuple[str, str]:
    """Return the integration's (type, version) from ``path/pyproject.toml``."""
    with open(path / "pyproject.toml", "rb") as toml_file:
        data = tomli.load(toml_file)
    project = data.get("project") or data.get("tool", {}).get("poetry") or {}
    return project["name"], project["version"]


def build_spec(
    integration_class: type[BaseIntegration], path: Path
) -> dict[str, Any] | None:
    spec = get_spec_file(path)
    if spec is None:
        return None
    integration_type, version = read_pyproject_identity(path)
    return {**spec, "type": integration_type, "version": version}


def build_port_app_config(
    integration_class: type[BaseIntegration], path: Path
) -> dict[str, Any] | None:
    config_class = integration_class.AppConfigHandlerClass.CONFIG_CLASS
    return build_port_app_config_json_schema(config_class)


def build_port_app_config_ui(
    integration_class: type[BaseIntegration], path: Path
) -> dict[str, Any] | None:
    config_class = integration_class.AppConfigHandlerClass.CONFIG_CLASS
    return build_port_app_config_ui_schema(config_class)


def build_factory_executor(
    integration_class: type[BaseIntegration], path: Path
) -> dict[str, Any] | None:
    contract = integration_class.factory_executor
    return contract.to_definition() if contract is not None else None


def _formats(schema: Any) -> set[str]:
    if isinstance(schema, list):
        return set().union(*map(_formats, schema))
    if not isinstance(schema, dict):
        return set()
    own = {schema["format"]} if isinstance(schema.get("format"), str) else set()
    return own.union(*map(_formats, schema.values()))


def build_actions(
    integration_class: type[BaseIntegration], path: Path
) -> dict[str, Any] | None:
    """The actions of the integration's executors that declare ACTION_INPUTS."""
    actions = []
    for executor in integration_class.action_executors:
        if executor.ACTION_INPUTS is None:
            continue
        inputs = executor.ACTION_INPUTS.model_json_schema()
        if unsupported := _formats(inputs) - {JQ_OBJECT_FORMAT}:
            raise ValueError(
                f"Action '{executor.ACTION_NAME}' uses unsupported input formats: "
                f"{', '.join(sorted(unsupported))}"
            )
        action = {
            "name": executor.ACTION_NAME,
            "icon": executor.ACTION_ICON,
            "description": executor.ACTION_DESCRIPTION,
            "inputs": inputs,
        }
        actions.append({key: value for key, value in action.items() if value})
    return {"actions": actions} if actions else None
