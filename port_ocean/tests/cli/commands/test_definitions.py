import json
from pathlib import Path
from typing import Literal
from unittest.mock import patch

from click.testing import CliRunner
from pydantic.v1 import Field

from port_ocean.cli.commands.definitions import definitions
from port_ocean.core.handlers.port_app_config.api import APIPortAppConfig
from port_ocean.core.handlers.port_app_config.models import (
    PortAppConfig,
    ResourceConfig,
)
from port_ocean.core.integrations.base import BaseIntegration


class _DemoResource(ResourceConfig):
    kind: Literal["demo"] = Field(title="Demo", description="Demo resource kind.")


class _DemoConfig(PortAppConfig):
    resources: list[_DemoResource] = Field(default_factory=list)  # type: ignore[assignment]


class _DemoHandler(APIPortAppConfig):
    CONFIG_CLASS = _DemoConfig


class DemoIntegration(BaseIntegration):
    AppConfigHandlerClass = _DemoHandler


def _integration(tmp_path: Path) -> Path:
    (tmp_path / ".port").mkdir(parents=True)
    (tmp_path / ".port" / "spec.json").write_text(
        json.dumps({"actions": [{"name": "run", "icon": "Port", "description": "Run"}]})
    )
    (tmp_path / "pyproject.toml").write_text(
        '[tool.poetry]\nname = "demo"\nversion = "1.0.0"\n'
    )
    return tmp_path


def _invoke(*args: str):  # type: ignore[no-untyped-def]
    with patch(
        "port_ocean.cli.commands.definitions._load_integration_class",
        return_value=DemoIntegration,
    ):
        return CliRunner().invoke(definitions, list(args))


def test_export_writes_every_available_definition(tmp_path: Path) -> None:
    # Arrange
    integration = _integration(tmp_path / "integration")
    out = tmp_path / "out"

    # Act
    result = _invoke("export", str(integration), "-o", str(out))

    # Assert
    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in out.iterdir()) == [
        "actions.json",
        "port_app_config.json",
        "port_app_config.ui.json",
        "spec.json",
    ]
    assert json.loads((out / "spec.json").read_text())["type"] == "demo"


def test_export_only_limits_the_output(tmp_path: Path) -> None:
    # Arrange
    integration = _integration(tmp_path / "integration")
    out = tmp_path / "out"

    # Act
    result = _invoke("export", str(integration), "-o", str(out), "--only", "actions")

    # Assert
    assert result.exit_code == 0, result.output
    assert [p.name for p in out.iterdir()] == ["actions.json"]


def test_export_rejects_unknown_definition(tmp_path: Path) -> None:
    # Arrange
    integration = _integration(tmp_path / "integration")

    # Act
    result = _invoke(
        "export", str(integration), "-o", str(tmp_path / "out"), "--only", "nope"
    )

    # Assert
    assert result.exit_code == 1


def test_export_continues_after_a_failed_definition_and_exits_non_zero(
    tmp_path: Path,
) -> None:
    # Arrange
    integration = _integration(tmp_path / "integration")
    out = tmp_path / "out"
    (integration / ".port" / "actions.json").write_text('{"actions": [{"name": 1}]}')

    # Act
    result = _invoke(
        "export", str(integration), "-o", str(out), "--only", "actions,spec"
    )

    # Assert
    assert result.exit_code == 1
    assert (out / "spec.json").is_file()
    assert not (out / "actions.json").exists()


def test_list_prints_type_and_file_name() -> None:
    # Act
    result = _invoke("list")

    # Assert
    assert "actions\tactions.json" in result.output
    assert "factory_executor\tfactory_executor.json" in result.output
