"""The actions definition: the integration's action_executors."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from port_ocean.core.integration_definitions.base import (
    DefinitionModel,
    IntegrationDefinition,
)
from port_ocean.core.integrations.base import BaseIntegration


class ActionModel(DefinitionModel):
    name: str
    icon: str | None = None
    description: str | None = None
    # JSON Schema of the executor's ACTION_INPUTS.
    inputs: dict[str, Any]


class ActionsModel(DefinitionModel):
    actions: list[ActionModel]


class ActionsDefinition(IntegrationDefinition[ActionsModel]):
    TYPE = "actions"
    FILE_NAME = "actions.json"

    @classmethod
    def build(
        cls, integration_class: type[BaseIntegration], path: Path
    ) -> ActionsModel | None:
        actions = [
            ActionModel(
                name=executor.ACTION_NAME,
                icon=executor.ACTION_ICON,
                description=executor.ACTION_DESCRIPTION,
                inputs=executor.ACTION_INPUTS.model_json_schema(),
            )
            for executor in integration_class.action_executors
        ]
        return ActionsModel(actions=actions) if actions else None
