import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from port_ocean.core.integration_definitions.manifest import (
    build_definitions,
    build_manifest,
    definition_sha,
    definitions_sha,
)
from port_ocean.core.integrations.base import BaseIntegration

_PRINT_SHA_SCRIPT = """
import json
from pathlib import Path
from port_ocean.core.integration_definitions.manifest import (
    build_definitions,
    definitions_sha,
)
from port_ocean.core.integrations.base import BaseIntegration

print(json.dumps(definitions_sha(build_definitions(BaseIntegration, Path(".")))))
"""


@pytest.fixture
def integration_dir(tmp_path: Path) -> Path:
    (tmp_path / ".port").mkdir()
    (tmp_path / ".port" / "spec.json").write_text(json.dumps({"description": "demo"}))
    (tmp_path / "pyproject.toml").write_text(
        '[tool.poetry]\nname = "demo"\nversion = "1.2.3"\n'
    )
    return tmp_path


def test_sha_ignores_key_order_but_not_content() -> None:
    # Act / Assert
    assert definition_sha({"a": 1, "b": [1, 2]}) == definition_sha(
        {"b": [1, 2], "a": 1}
    )
    assert definition_sha({"a": [1, 2]}) != definition_sha({"a": [2, 1]})


def test_spec_sha_ignores_type_and_version_only() -> None:
    # Arrange
    spec = {"type": "demo", "version": "1.0.0", "description": "a"}

    # Act
    sha = definitions_sha({"spec": spec})

    # Assert
    assert sha == definitions_sha({"spec": {**spec, "version": "2.0.0"}})
    assert sha != definitions_sha({"spec": {**spec, "description": "b"}})


def test_version_is_part_of_the_sha_of_other_definitions() -> None:
    # Act / Assert
    assert definitions_sha({"actions": {"version": "1"}}) != definitions_sha(
        {"actions": {"version": "2"}}
    )


def test_sha_is_the_same_in_processes_with_different_hash_seeds(
    integration_dir: Path,
) -> None:
    # Act
    outputs = {
        subprocess.run(
            [sys.executable, "-c", _PRINT_SHA_SCRIPT],
            cwd=integration_dir,
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()[-1]
        for seed in ("1", "2")
    }

    # Assert
    assert len(outputs) == 1


def test_build_definitions_leaves_out_what_the_integration_does_not_have(
    integration_dir: Path,
) -> None:
    # Act
    definitions = build_definitions(BaseIntegration, integration_dir)

    # Assert
    assert list(definitions) == ["spec"]


def test_build_definitions_raises_when_one_fails(tmp_path: Path) -> None:
    # Arrange: a spec without a pyproject.toml cannot be built
    (tmp_path / ".port").mkdir()
    (tmp_path / ".port" / "spec.json").write_text("{}")

    # Act / Assert
    with pytest.raises(FileNotFoundError):
        build_definitions(BaseIntegration, tmp_path)


def test_manifest_describes_the_release(integration_dir: Path) -> None:
    # Arrange
    definitions: dict[str, dict[str, Any]] = {"actions": {"actions": []}}

    # Act
    with patch("port_ocean.core.integration_definitions.manifest.__version__", "9.9.9"):
        manifest = build_manifest(integration_dir, definitions)

    # Assert
    assert manifest == {
        "type": "demo",
        "version": "1.2.3",
        "oceanCoreVersion": "9.9.9",
        "definitionsSha": definitions_sha(definitions),
    }
