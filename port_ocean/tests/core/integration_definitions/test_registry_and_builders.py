import json
from pathlib import Path
from typing import Literal

import pytest
from pydantic.v1 import Field

from port_ocean.core.integration_definitions import (
    DEFINITIONS,
    UnknownDefinitionError,
    build_definition,
    content_hash,
    select_definitions,
)
from port_ocean.core.integrations.base import BaseIntegration
from port_ocean.core.handlers.port_app_config.api import APIPortAppConfig
from port_ocean.core.handlers.port_app_config.models import (
    PortAppConfig,
    ResourceConfig,
)


class _DemoResource(ResourceConfig):
    kind: Literal["demo"] = Field(title="Demo", description="Demo resource kind.")


class _DemoConfig(PortAppConfig):
    resources: list[_DemoResource] = Field(default_factory=list)  # type: ignore[assignment]


class _DemoHandler(APIPortAppConfig):
    CONFIG_CLASS = _DemoConfig


class DemoIntegration(BaseIntegration):
    AppConfigHandlerClass = _DemoHandler


_REPO_ROOT = Path(__file__).resolve().parents[4]


@pytest.fixture
def integration_dir(tmp_path: Path) -> Path:
    (tmp_path / ".port").mkdir()
    (tmp_path / ".port" / "spec.json").write_text(
        json.dumps(
            {
                "description": "demo",
                "actionsProcessingEnabled": True,
                "actions": [{"name": "run", "icon": "Port", "description": "Run"}],
            }
        )
    )
    (tmp_path / "pyproject.toml").write_text(
        '[tool.poetry]\nname = "demo"\nversion = "1.2.3"\n'
    )
    return tmp_path


def test_select_definitions_defaults_to_all() -> None:
    # Act / Assert
    assert [d.type for d in select_definitions()] == list(DEFINITIONS)


def test_select_definitions_filters_and_rejects_unknown() -> None:
    # Act / Assert
    assert [d.type for d in select_definitions(["actions"])] == ["actions"]
    with pytest.raises(UnknownDefinitionError, match="nope"):
        select_definitions(["nope"])


def test_file_names_match_the_ci_definition_list() -> None:
    # Arrange
    listed = [
        line.split("\t")
        for line in (_REPO_ROOT / "scripts/ci/integration_definition_files.txt")
        .read_text()
        .splitlines()
        if line
    ]

    # Act
    expected = [[d.type, d.file_name] for d in DEFINITIONS.values() if d.type != "spec"]

    # Assert
    assert listed == expected


def test_spec_builder_adds_type_and_version(integration_dir: Path) -> None:
    # Act
    spec = build_definition(DEFINITIONS["spec"], BaseIntegration, integration_dir)

    # Assert
    assert spec is not None
    assert spec["type"] == "demo"
    assert spec["version"] == "1.2.3"


def test_actions_builder_reads_the_spec_slice(integration_dir: Path) -> None:
    # Act
    actions = build_definition(DEFINITIONS["actions"], BaseIntegration, integration_dir)

    # Assert
    assert actions is not None
    assert [a["name"] for a in actions["actions"]] == ["run"]
    assert actions["actionsProcessingEnabled"] is True


def test_actions_builder_prefers_actions_json(integration_dir: Path) -> None:
    # Arrange
    (integration_dir / ".port" / "actions.json").write_text(
        json.dumps(
            {"actions": [{"name": "other", "icon": "Port", "description": "Other"}]}
        )
    )

    # Act
    actions = build_definition(DEFINITIONS["actions"], BaseIntegration, integration_dir)

    # Assert
    assert actions is not None
    assert [a["name"] for a in actions["actions"]] == ["other"]


def test_actions_builder_returns_none_without_actions(tmp_path: Path) -> None:
    # Arrange
    (tmp_path / ".port").mkdir()
    (tmp_path / ".port" / "spec.json").write_text(json.dumps({"description": "x"}))

    # Act / Assert
    assert build_definition(DEFINITIONS["actions"], BaseIntegration, tmp_path) is None


def test_factory_executor_builder_returns_none_by_default(tmp_path: Path) -> None:
    # Act / Assert
    assert (
        build_definition(DEFINITIONS["factory_executor"], BaseIntegration, tmp_path)
        is None
    )


def test_port_app_config_builders_return_schemas(tmp_path: Path) -> None:
    # Act
    schema = build_definition(DEFINITIONS["port_app_config"], DemoIntegration, tmp_path)
    ui = build_definition(DEFINITIONS["port_app_config_ui"], DemoIntegration, tmp_path)

    # Assert
    assert schema is not None and "properties" in schema
    assert ui is not None and "demo" in ui["kinds"]


def test_content_hash_is_stable_across_key_order() -> None:
    # Act / Assert
    assert content_hash({"a": 1, "b": [1, 2]}) == content_hash({"b": [1, 2], "a": 1})
    assert content_hash({"a": 1}) != content_hash({"a": 2})
