"""Registry of the versioned definitions an integration publishes.

Adding a definition is one row here plus its model and builder. The CLI export,
the release workflow and the runtime sync all iterate this registry, so
none of them needs to change.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from port_ocean.core.integration_definitions import builders
from port_ocean.core.integrations.base import BaseIntegration

# Returns None when the integration has nothing to publish for that definition.
DefinitionBuilder = Callable[[type[BaseIntegration], Path], dict[str, Any] | None]


class UnknownDefinitionError(ValueError):
    pass


@dataclass(frozen=True)
class IntegrationDefinitionSpec:
    type: str
    build: DefinitionBuilder

    @property
    def file_name(self) -> str:
        """Path of the exported file, relative to the definitions directory."""
        return f"{self.type}/default.json"


DEFINITIONS: dict[str, IntegrationDefinitionSpec] = {
    spec.type: spec
    for spec in (
        IntegrationDefinitionSpec("spec", builders.build_spec),
        IntegrationDefinitionSpec("port-app-config", builders.build_port_app_config),
        IntegrationDefinitionSpec(
            "port-app-config-ui", builders.build_port_app_config_ui
        ),
        IntegrationDefinitionSpec("actions", builders.build_actions),
    )
}


def select_definitions(
    only: Iterable[str] | None = None,
) -> list[IntegrationDefinitionSpec]:
    if not only:
        return list(DEFINITIONS.values())
    unknown = [
        definition_type
        for definition_type in only
        if definition_type not in DEFINITIONS
    ]
    if unknown:
        raise UnknownDefinitionError(
            f"Unknown definition '{', '.join(unknown)}'. Available: {', '.join(DEFINITIONS)}"
        )
    return [DEFINITIONS[definition_type] for definition_type in only]
