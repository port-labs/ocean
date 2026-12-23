"""The manifest a release publishes: the sha of each of its definitions.

Release CI and the running integration both use this module. Port only compares
the resulting strings, so the two always agree on how a sha is calculated.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from pydantic import BaseModel, Field

from port_ocean.core.integration_definitions.base import DefinitionModel
from port_ocean.core.integration_definitions.registry import DEFINITIONS
from port_ocean.core.integrations.base import BaseIntegration
from port_ocean.version import __version__

MANIFEST_FILE_NAME = "manifest.json"


class Manifest(BaseModel):
    ocean_core_version: str = Field(alias="oceanCoreVersion")
    definitions_sha: dict[str, str] = Field(alias="definitionsSha")


def definitions_sha(definitions: Mapping[str, DefinitionModel]) -> dict[str, str]:
    """The sha of each definition, by definition type."""
    return {
        definition_type: definition.sha()
        for definition_type, definition in definitions.items()
    }


def build_definitions(
    integration_class: type[BaseIntegration], path: Path
) -> dict[str, DefinitionModel]:
    """Every definition the integration has. Raises if any of them fails to build."""
    definitions = {}
    for definition in DEFINITIONS.values():
        content = definition.build(integration_class, path)
        if content is not None:
            definitions[definition.TYPE] = content
    return definitions


def build_manifest(definitions: Mapping[str, DefinitionModel]) -> Manifest:
    return Manifest(
        oceanCoreVersion=__version__, definitionsSha=definitions_sha(definitions)
    )
