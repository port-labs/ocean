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

DefinitionBuilder = Callable[[type[BaseIntegration], Path], dict[str, Any] | None]


class UnknownDefinitionError(ValueError):
    pass


class DefinitionBuildError(RuntimeError):
    pass


@dataclass(frozen=True)
class IntegrationDefinitionSpec:
    type: str
    file_name: str
    build: DefinitionBuilder
    # An optional definition may return None ("nothing to publish").
    optional: bool = True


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
    registry: dict[str, IntegrationDefinitionSpec] | None = None,
) -> list[IntegrationDefinitionSpec]:
    registry = DEFINITIONS if registry is None else registry
    if not only:
        return list(registry.values())
    selected: list[IntegrationDefinitionSpec] = []
    for definition_type in only:
        if definition_type not in registry:
            raise UnknownDefinitionError(
                f"Unknown definition '{definition_type}'. "
                f"Available: {', '.join(registry)}"
            )
        selected.append(registry[definition_type])
    return selected


def build_definition(
    definition: IntegrationDefinitionSpec,
    integration_class: type[BaseIntegration],
    path: Path,
) -> dict[str, Any] | None:
    content = definition.build(integration_class, path)
    if content is None and not definition.optional:
        raise DefinitionBuildError(
            f"Definition '{definition.type}' is required but produced no content"
        )
    return content


def content_hash(content: dict[str, Any]) -> str:
    """sha256 of the canonical JSON of *content* (stable across key order)."""
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
