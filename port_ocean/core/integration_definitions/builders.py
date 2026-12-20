"""Pure builders of the integration definitions.

Each builder takes the integration class and the integration directory (the one
that holds ``.port/``) and returns the definition as a JSON-serialisable dict,
or ``None`` when the integration has nothing to publish for that definition.
Builders do no network access and write no files: the CLI writes their result
to disk and the runtime publisher sends it to Port.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import tomli

from port_ocean.core.handlers.integration_actions.models import (
    IntegrationActionsDocument,
)
from port_ocean.core.handlers.port_app_config.schema import (
    build_port_app_config_json_schema,
    build_port_app_config_ui_schema,
)
from port_ocean.core.integrations.base import BaseIntegration
from port_ocean.utils.misc import SPEC_FILE_NAME, get_spec_file

ACTIONS_FILE_NAME = "actions.json"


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
    contract = integration_class.FactoryExecutorHandler.contract()
    return contract.to_definition() if contract is not None else None


def build_actions(
    integration_class: type[BaseIntegration], path: Path
) -> dict[str, Any] | None:
    """Prefer ``.port/actions.json`` when present, else the action slice of the spec."""
    actions_file = path / ".port" / ACTIONS_FILE_NAME
    if actions_file.is_file():
        raw = json.loads(actions_file.read_text(encoding="utf-8"))
        return IntegrationActionsDocument.parse_obj(raw).to_definition()

    spec = get_spec_file(path)
    if spec is None or (
        "actions" not in spec and "actionsProcessingEnabled" not in spec
    ):
        return None
    document = IntegrationActionsDocument.parse_obj(
        {
            "actionsProcessingEnabled": spec.get(
                "actionsProcessingEnabled", bool(spec.get("actions"))
            ),
            "actions": spec.get("actions", []),
        }
    )
    return document.to_definition()


__all__ = [
    "ACTIONS_FILE_NAME",
    "SPEC_FILE_NAME",
    "build_actions",
    "build_factory_executor",
    "build_port_app_config",
    "build_port_app_config_ui",
    "build_spec",
    "read_pyproject_identity",
]
