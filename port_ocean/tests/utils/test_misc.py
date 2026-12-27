import json
from pathlib import Path

import pytest

from port_ocean.exceptions.spec import (
    MalformedSpecError,
    SpecFileError,
    SpecNotFoundError,
)
from port_ocean.utils.misc import get_pyproject_data, get_spec_file, get_spec_kinds


def test_get_spec_file_loads_json_spec(tmp_path: Path) -> None:
    # Arrange
    spec_dir = tmp_path / ".port"
    spec_dir.mkdir()
    (spec_dir / "spec.json").write_text(json.dumps({"type": "json"}))

    # Act
    result = get_spec_file(tmp_path)

    # Assert
    assert result == {"type": "json"}


def test_get_spec_file_returns_none_when_missing(tmp_path: Path) -> None:
    # Act
    result = get_spec_file(tmp_path)

    # Assert
    assert result is None


def test_get_spec_file_raises_on_invalid_json(tmp_path: Path) -> None:
    # Arrange
    spec_dir = tmp_path / ".port"
    spec_dir.mkdir()
    (spec_dir / "spec.json").write_text("{invalid json")

    # Act + Assert
    with pytest.raises(SpecFileError, match="invalid JSON"):
        get_spec_file(tmp_path)


def test_get_spec_file_raises_when_json_is_not_an_object(tmp_path: Path) -> None:
    # Arrange
    spec_dir = tmp_path / ".port"
    spec_dir.mkdir()
    (spec_dir / "spec.json").write_text(json.dumps(["not", "an", "object"]))

    # Act + Assert
    with pytest.raises(SpecFileError, match="must contain a JSON object"):
        get_spec_file(tmp_path)


def test_get_spec_kinds_returns_unique_kinds_from_json_spec(tmp_path: Path) -> None:
    # Arrange
    spec_dir = tmp_path / ".port"
    spec_dir.mkdir()
    spec = {
        "features": [
            {
                "type": "exporter",
                "resources": [
                    {"kind": "repository"},
                    {"kind": "pull-request"},
                    {"kind": "repository"},
                ],
            },
            {"type": "exporter", "resources": [{"kind": "team"}]},
        ]
    }
    (spec_dir / "spec.json").write_text(json.dumps(spec))

    # Act
    result = get_spec_kinds(tmp_path)

    # Assert
    assert set(result) == {"repository", "pull-request", "team"}


def test_get_spec_kinds_skips_non_exporter_features(tmp_path: Path) -> None:
    # Arrange
    spec_dir = tmp_path / ".port"
    spec_dir.mkdir()
    spec = {
        "features": [
            {"type": "gitops", "section": "GitOps"},
            {
                "type": "exporter",
                "section": "Git Providers",
                "resources": [{"kind": "projects"}],
            },
        ]
    }
    (spec_dir / "spec.json").write_text(json.dumps(spec))

    # Act
    result = get_spec_kinds(tmp_path)

    # Assert
    assert result == ["projects"]


def test_get_spec_kinds_returns_empty_list_when_no_resources(tmp_path: Path) -> None:
    # Arrange
    spec_dir = tmp_path / ".port"
    spec_dir.mkdir()
    (spec_dir / "spec.json").write_text(json.dumps({"features": []}))

    # Act
    result = get_spec_kinds(tmp_path)

    # Assert
    assert result == []


def test_get_spec_kinds_raises_when_spec_is_missing(tmp_path: Path) -> None:
    # Act + Assert
    with pytest.raises(SpecNotFoundError, match="Failed to load spec"):
        get_spec_kinds(tmp_path)


def test_get_spec_kinds_raises_when_features_key_is_missing(tmp_path: Path) -> None:
    # Arrange
    spec_dir = tmp_path / ".port"
    spec_dir.mkdir()
    (spec_dir / "spec.json").write_text(json.dumps({"title": "Missing features"}))

    # Act + Assert
    with pytest.raises(MalformedSpecError, match="Missing expected key 'features'"):
        get_spec_kinds(tmp_path)


def test_get_spec_kinds_raises_when_resources_key_is_missing(tmp_path: Path) -> None:
    # Arrange
    spec_dir = tmp_path / ".port"
    spec_dir.mkdir()
    (spec_dir / "spec.json").write_text(
        json.dumps({"features": [{"type": "exporter"}]})
    )

    # Act + Assert
    with pytest.raises(MalformedSpecError, match="Missing expected key 'resources'"):
        get_spec_kinds(tmp_path)


def test_get_spec_kinds_raises_when_kind_key_is_missing(tmp_path: Path) -> None:
    # Arrange
    spec_dir = tmp_path / ".port"
    spec_dir.mkdir()
    (spec_dir / "spec.json").write_text(
        json.dumps(
            {
                "features": [
                    {
                        "type": "exporter",
                        "resources": [{"title": "Repository"}],
                    }
                ]
            }
        )
    )

    # Act + Assert
    with pytest.raises(MalformedSpecError, match="Missing expected key 'kind'"):
        get_spec_kinds(tmp_path)


def test_get_pyproject_data_reads_poetry_table_from_path(tmp_path: Path) -> None:
    # Arrange
    (tmp_path / "pyproject.toml").write_text(
        '[tool.poetry]\nname = "demo"\nversion = "1.2.3"\n'
    )

    # Act
    result = get_pyproject_data(tmp_path)

    # Assert
    assert result == {"name": "demo", "version": "1.2.3"}


def test_get_pyproject_data_returns_none_when_missing(tmp_path: Path) -> None:
    # Act / Assert
    assert get_pyproject_data(tmp_path) is None
