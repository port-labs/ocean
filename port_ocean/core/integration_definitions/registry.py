"""Registry of the versioned definitions an integration publishes.

Adding a definition is one row here plus its model and builder. The CLI export,
the release workflow and the runtime publisher all iterate this registry, so
none of them needs to change.
"""

from __future__ import annotations

import hashlib
import json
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
    file_name: str
    build: DefinitionBuilder


DEFINITIONS: dict[str, IntegrationDefinitionSpec] = {
    spec.type: spec
    for spec in (
        IntegrationDefinitionSpec("spec", "spec.json", builders.build_spec),
        IntegrationDefinitionSpec(
            "port_app_config", "port_app_config.json", builders.build_port_app_config
        ),
        IntegrationDefinitionSpec(
            "port_app_config_ui",
            "port_app_config.ui.json",
            builders.build_port_app_config_ui,
        ),
        IntegrationDefinitionSpec(
            "factory_executor", "factory_executor.json", builders.build_factory_executor
        ),
        IntegrationDefinitionSpec("actions", "actions.json", builders.build_actions),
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


def content_hash(content: dict[str, Any]) -> str:
    """sha256 of the canonical JSON of *content* (stable across key order)."""
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
