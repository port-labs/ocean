"""The sha of each definition, and the manifest a release publishes.

Release CI and the running integration both use this module. Port only compares
the resulting strings, so the two always agree on how a sha is calculated.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from port_ocean.core.integration_definitions.registry import DEFINITIONS
from port_ocean.core.integrations.base import BaseIntegration
from port_ocean.utils.misc import get_pyproject_data
from port_ocean.version import __version__

MANIFEST_FILE_NAME = "manifest.json"

# The builder adds these to the spec. Without this, every version bump would look
# like a change of the spec.
_SPEC_FIELDS_NOT_IN_SHA = ("type", "version")


def definition_sha(content: dict[str, Any]) -> str:
    """sha256 of the canonical JSON of *content* (stable across key order)."""
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def definitions_sha(definitions: dict[str, dict[str, Any]]) -> dict[str, str]:
    """The sha of each definition, by definition type."""
    result = {}
    for definition_type, content in definitions.items():
        if definition_type == "spec":
            content = {
                key: value
                for key, value in content.items()
                if key not in _SPEC_FIELDS_NOT_IN_SHA
            }
        result[definition_type] = definition_sha(content)
    return result


def build_definitions(
    integration_class: type[BaseIntegration], path: Path
) -> dict[str, dict[str, Any]]:
    """Every definition the integration has. Raises if any of them fails to build."""
    definitions = {}
    for definition in DEFINITIONS.values():
        content = definition.build(integration_class, path)
        if content is not None:
            definitions[definition.type] = content
    return definitions


def build_manifest(
    path: Path, definitions: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    pyproject = get_pyproject_data(path)
    if pyproject is None:
        raise FileNotFoundError(f"No pyproject.toml found in {path}")
    return {
        "type": pyproject["name"],
        "version": pyproject["version"],
        "oceanCoreVersion": __version__,
        "definitionsSha": definitions_sha(definitions),
    }
