import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from port_ocean.core.handlers.actions.definition import ActionsModel
from port_ocean.core.integration_definitions.manifest import (
    build_definitions,
    build_manifest,
    definitions_sha,
)
from port_ocean.core.integration_definitions.spec import SpecModel
from port_ocean.core.integrations.base import BaseIntegration

_SPEC = {"description": "demo", "icon": "Demo", "configurations": []}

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
    (tmp_path / ".port" / "spec.json").write_text(json.dumps(_SPEC))
    (tmp_path / "pyproject.toml").write_text(
        '[tool.poetry]\nname = "demo"\nversion = "1.2.3"\n'
    )
    return tmp_path


def _spec(**content: Any) -> SpecModel:
    return SpecModel.model_validate(
        {**_SPEC, "type": "demo", "version": "1.0.0", **content}
    )


def test_unknown_keys_are_kept_and_unset_keys_are_left_out() -> None:
    # Arrange
    content = {
        **_SPEC,
        "type": "demo",
        "version": "1.0.0",
        "actionsProcessingEnabled": True,
        "features": [{"type": "exporter", "resources": [{"kind": "a", "new": 1}]}],
        "configurations": [{"name": "token", "type": "string"}],
        "new": {"nested": 1},
    }

    # Act / Assert
    assert SpecModel.model_validate(content).to_json_dict() == content


def test_null_keys_are_left_out() -> None:
    # Act / Assert
    assert "docs" not in _spec(docs=None).to_json_dict()
    assert _spec(docs=None).sha() == _spec().sha()


def test_sha_ignores_key_order_but_not_content() -> None:
    # Act / Assert
    assert _spec(a=1, b=[1, 2]).sha() == _spec(b=[1, 2], a=1).sha()
    assert _spec(a=[1, 2]).sha() != _spec(a=[2, 1]).sha()


def test_spec_sha_ignores_type_and_version_only() -> None:
    # Arrange
    sha = _spec(description="a").sha()

    # Act / Assert
    assert sha == _spec(description="a", type="other", version="2.0.0").sha()
    assert sha != _spec(description="b").sha()


def test_version_is_part_of_the_sha_of_other_definitions() -> None:
    # Arrange
    first, second = (
        ActionsModel.model_validate({"actions": [], "version": version})
        for version in ("1", "2")
    )

    # Act / Assert
    assert first.sha() != second.sha()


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


def test_manifest_has_the_core_version_and_the_shas() -> None:
    # Arrange
    definitions = {"actions": ActionsModel(actions=[])}

    # Act
    with patch("port_ocean.core.integration_definitions.manifest.__version__", "9.9.9"):
        manifest = build_manifest(definitions)

    # Assert
    assert manifest.model_dump(by_alias=True) == {
        "oceanCoreVersion": "9.9.9",
        "definitionsSha": definitions_sha(definitions),
    }
