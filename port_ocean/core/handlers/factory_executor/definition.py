"""The factory executor definition: the integration's factory_executor contract."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Self

from pydantic import Field

from port_ocean.core.handlers.factory_executor.models import FactoryAction
from port_ocean.core.integration_definitions.base import (
    DefinitionModel,
    IntegrationDefinition,
)
from port_ocean.core.integrations.base import BaseIntegration


class FactoryActionModel(DefinitionModel):
    name: str
    # Sent as inputs of the action, next to what the factory sends.
    pinned_inputs: dict[str, Any] | None = Field(default=None, alias="pinnedInputs")

    @classmethod
    def of(cls, action: FactoryAction) -> Self:
        return cls(
            name=action.executor.ACTION_NAME, pinned_inputs=action.pinned_inputs or None
        )


class FactoryExecutorActions(DefinitionModel):
    """The actions the factory runs."""

    start: FactoryActionModel
    resume: FactoryActionModel
    cancel: FactoryActionModel | None = None


class FactoryExecutorModel(DefinitionModel):
    title: str
    actions: FactoryExecutorActions
    # JSON Schema of the settings.
    settings_schema: dict[str, Any] = Field(alias="settingsSchema")
    instructions: str | None = None


class FactoryExecutorDefinition(IntegrationDefinition[FactoryExecutorModel]):
    TYPE = "factory-executor"
    FILE_NAME = "factory_executor.json"

    @classmethod
    def build(
        cls, integration_class: type[BaseIntegration], path: Path
    ) -> FactoryExecutorModel | None:
        contract = integration_class.factory_executor
        if contract is None:
            return None
        unlisted = [
            executor.ACTION_NAME
            for executor in contract.executors
            if executor not in integration_class.action_executors
        ]
        if unlisted:
            raise ValueError(
                f"Factory executor actions {unlisted} must be listed in action_executors"
            )
        return FactoryExecutorModel(
            title=contract.title,
            actions=FactoryExecutorActions(
                start=FactoryActionModel.of(contract.start),
                resume=FactoryActionModel.of(contract.resume or contract.start),
                cancel=(
                    FactoryActionModel.of(contract.cancel) if contract.cancel else None
                ),
            ),
            settings_schema=contract.settings_schema(),
            instructions=contract.instructions,
        )
