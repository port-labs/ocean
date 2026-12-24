"""The port-app-config and port-app-config-ui definitions.

The default PortAppConfig declares no kinds, so it has nothing to publish.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from port_ocean.core.handlers.port_app_config.models import PortAppConfig
from port_ocean.core.handlers.port_app_config.schema import (
    build_port_app_config_json_schema,
    build_port_app_config_ui_schema,
)
from port_ocean.core.integration_definitions.base import (
    DefinitionModel,
    IntegrationDefinition,
)
from port_ocean.core.integrations.base import BaseIntegration


class PortAppConfigModel(DefinitionModel):
    """Published as ``port_app_config.json``: JSON Schema of the integration's ``CONFIG_CLASS``.

    Port uses this to validate the mapping users save in the UI. It describes config
    fields and resource kinds, not how the form is laid out.
    """

    title: str
    type: str
    properties: dict[str, Any]
    definitions: dict[str, Any] = {}


class PortAppConfigUiKind(DefinitionModel):
    """Per resource-kind block inside ``port_app_config.ui.json``."""

    title: str | None = None
    description: str | None = None
    selectors: dict[str, Any] | None = None


class PortAppConfigUiModel(DefinitionModel):
    """Published as ``port_app_config.ui.json``: UI metadata for the mapping form.

    Complements ``PortAppConfigModel``: same integration config, but titles,
    descriptions, and selectors Port shows when users edit port-app-config.
    """

    kinds: dict[str, PortAppConfigUiKind]


class PortAppConfigDefinition(IntegrationDefinition[PortAppConfigModel]):
    """Builds the port-app-config definition from the integration's config class."""

    TYPE = "port-app-config"
    FILE_NAME = "port_app_config.json"

    @classmethod
    def build(
        cls, integration_class: type[BaseIntegration], path: Path
    ) -> PortAppConfigModel | None:
        config_class = integration_class.AppConfigHandlerClass.CONFIG_CLASS
        # Default PortAppConfig has no custom kinds or fields to publish.
        if config_class is PortAppConfig:
            return None
        return PortAppConfigModel.model_validate(
            build_port_app_config_json_schema(config_class)
        )


class PortAppConfigUiDefinition(IntegrationDefinition[PortAppConfigUiModel]):
    """Builds the port-app-config-ui definition from the integration's config class."""

    TYPE = "port-app-config-ui"
    FILE_NAME = "port_app_config.ui.json"

    @classmethod
    def build(
        cls, integration_class: type[BaseIntegration], path: Path
    ) -> PortAppConfigUiModel | None:
        config_class = integration_class.AppConfigHandlerClass.CONFIG_CLASS
        if config_class is PortAppConfig:
            return None
        return PortAppConfigUiModel.model_validate(
            build_port_app_config_ui_schema(config_class)
        )
