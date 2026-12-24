"""The manifest a release publishes: the sha of each of its definitions.

Release CI and the running integration both use this module. Port only compares
the resulting strings, so the two always agree on how a sha is calculated.
"""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, Field

from port_ocean.core.integration_definitions.base import DefinitionModel
from port_ocean.version import __version__

MANIFEST_FILE_NAME = "manifest.json"


class Manifest(BaseModel):
    ocean_core_version: str = Field(alias="oceanCoreVersion")
    definitions_sha: dict[str, str] = Field(alias="definitionsSha")


def build_manifest(definitions: Mapping[str, DefinitionModel]) -> Manifest:
    return Manifest(
        oceanCoreVersion=__version__,
        definitionsSha={
            definition_type: definition.sha()
            for definition_type, definition in definitions.items()
        },
    )
