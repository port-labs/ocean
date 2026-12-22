"""Pure builders of the integration definitions.

Each builder takes the integration class and the integration directory (the one
that holds ``.port/``) and returns the definition as a JSON-serialisable dict,
or ``None`` when the integration has nothing to publish for that definition.
Builders do no network access and write no files: the CLI writes their result
to disk and the runtime sync sends it to Port.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from port_ocean.core.handlers.port_app_config.models import PortAppConfig
from port_ocean.core.handlers.port_app_config.schema import (
    build_port_app_config_json_schema,
    build_port_app_config_ui_schema,
)
from port_ocean.core.integrations.base import BaseIntegration
from port_ocean.utils.misc import get_pyproject_data, get_spec_file


def build_spec(
    integration_class: type[BaseIntegration], path: Path
) -> dict[str, Any] | None:
    spec = get_spec_file(path)
    if spec is None:
        return None
    pyproject = get_pyproject_data(path)
    if pyproject is None:
        raise FileNotFoundError(f"No pyproject.toml found in {path}")
    return {**spec, "type": pyproject["name"], "version": pyproject["version"]}


def _declared_config_class(
    integration_class: type[BaseIntegration],
) -> type[PortAppConfig] | None:
    """The integration's own config class, or None when it uses the default one.

    The default class declares no kinds, so there is no schema to publish for it.
    """
    config_class = integration_class.AppConfigHandlerClass.CONFIG_CLASS
    return None if config_class is PortAppConfig else config_class


def build_port_app_config(
    integration_class: type[BaseIntegration], path: Path
) -> dict[str, Any] | None:
    config_class = _declared_config_class(integration_class)
    return build_port_app_config_json_schema(config_class) if config_class else None


def build_port_app_config_ui(
    integration_class: type[BaseIntegration], path: Path
) -> dict[str, Any] | None:
    config_class = _declared_config_class(integration_class)
    return build_port_app_config_ui_schema(config_class) if config_class else None


def build_actions(
    integration_class: type[BaseIntegration], path: Path
) -> dict[str, Any] | None:
    """The actions of the integration's executors that declare ACTION_INPUTS."""
    actions = []
    for executor in integration_class.action_executors:
        if executor.ACTION_INPUTS is None:
            continue
        action = {
            "name": executor.ACTION_NAME,
            "icon": executor.ACTION_ICON,
            "description": executor.ACTION_DESCRIPTION,
            "inputs": executor.ACTION_INPUTS.model_json_schema(),
        }
        actions.append({key: value for key, value in action.items() if value})
    return {"actions": actions} if actions else None
