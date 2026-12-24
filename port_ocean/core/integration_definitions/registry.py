"""Registry of the versioned definitions an integration publishes.

To add a definition, subclass IntegrationDefinition and list the class here. The
CLI export, the release workflow and the runtime sync all iterate this registry,
so none of them needs to change.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from port_ocean.core.handlers.actions.definition import ActionsDefinition
from port_ocean.core.handlers.factory_executor.definition import (
    FactoryExecutorDefinition,
)
from port_ocean.core.handlers.port_app_config.definition import (
    PortAppConfigDefinition,
    PortAppConfigUiDefinition,
)
from port_ocean.core.integration_definitions.base import IntegrationDefinition
from port_ocean.core.integration_definitions.spec import SpecDefinition

DefinitionClass = type[IntegrationDefinition[Any]]


_DEFINITION_CLASSES: tuple[DefinitionClass, ...] = (
    SpecDefinition,
    PortAppConfigDefinition,
    PortAppConfigUiDefinition,
    FactoryExecutorDefinition,
    ActionsDefinition,
)

DEFINITIONS: dict[str, DefinitionClass] = {
    definition.TYPE: definition for definition in _DEFINITION_CLASSES
}


def select_definitions(only: Iterable[str] | None = None) -> list[DefinitionClass]:
    if not only:
        return list[DefinitionClass](DEFINITIONS.values())
    unknown = [
        definition_type
        for definition_type in only
        if definition_type not in DEFINITIONS
    ]
    if unknown:
        raise ValueError(
            f"Unknown definition '{', '.join(unknown)}'. Available: {', '.join(DEFINITIONS)}"
        )
    return [DEFINITIONS[definition_type] for definition_type in only]
