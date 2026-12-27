"""The spec definition: ``.port/spec.json`` plus the integration's type and version."""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar

from pydantic import Field

from port_ocean.core.integration_definitions.base import (
    DefinitionModel,
    IntegrationDefinition,
)
from port_ocean.core.integrations.base import BaseIntegration
from port_ocean.utils.misc import get_pyproject_data, get_spec_file


class SpecConfiguration(DefinitionModel):
    name: str
    type: str
    required: bool = False
    sensitive: bool = False
    description: str | None = None
    default: Any = None


class SpecSaas(DefinitionModel):
    enabled: bool


class SpecModel(DefinitionModel):
    # Added by SpecDefinition. Hashing them would make every version bump look
    # like a change of the spec.
    SHA_EXCLUDED_KEYS: ClassVar[frozenset[str]] = frozenset({"type", "version"})

    type: str
    version: str
    description: str
    icon: str
    configurations: list[SpecConfiguration]
    # Not in the spec that `ocean new` scaffolds.
    title: str | None = None
    docs: str | None = None
    saas: SpecSaas | None = None
    actions_processing_enabled: bool = Field(
        default=False, alias="actionsProcessingEnabled"
    )


class SpecDefinition(IntegrationDefinition[SpecModel]):
    TYPE = "spec"
    FILE_NAME = "spec.json"

    @classmethod
    def build(
        cls, integration_class: type[BaseIntegration], path: Path
    ) -> SpecModel | None:
        spec = get_spec_file(path)
        if spec is None:
            return None
        pyproject = get_pyproject_data(path)
        if pyproject is None:
            raise FileNotFoundError(f"No pyproject.toml found in {path}")
        return SpecModel.model_validate(
            {**spec, "type": pyproject["name"], "version": pyproject["version"]}
        )
