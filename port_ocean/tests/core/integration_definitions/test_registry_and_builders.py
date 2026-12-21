import json
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import pytest
from pydantic.v1 import Field

from port_ocean.core.integration_definitions.registry import (
    DEFINITIONS,
    UnknownDefinitionError,
    content_hash,
    select_definitions,
)
from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor
from port_ocean.config.base import SchemaFormat, formatted_field
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.handlers.factory_executor.models import FactoryExecutor
from port_ocean.core.integrations.base import BaseIntegration
from port_ocean.core.models import IntegrationRun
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


@pytest.fixture
def integration_dir(tmp_path: Path) -> Path:
    (tmp_path / ".port").mkdir()
    (tmp_path / ".port" / "spec.json").write_text(
        json.dumps(
            {
                "description": "demo",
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


def test_spec_builder_adds_type_and_version(integration_dir: Path) -> None:
    # Act
    spec = DEFINITIONS["spec"].build(BaseIntegration, integration_dir)

    # Assert
    assert spec is not None
    assert spec["type"] == "demo"
    assert spec["version"] == "1.2.3"


class _Executor(AbstractExecutor):
    async def is_close_to_rate_limit(self, run: IntegrationRun) -> bool:
        return False

    async def get_remaining_seconds_until_rate_limit(
        self, run: IntegrationRun
    ) -> float:
        return 0

    async def execute(self, run: IntegrationRun) -> None:
        pass


class _RunInputs(AbstractActionInput):
    message: str
    payload: dict[str, Any] | None = formatted_field(
        SchemaFormat.JQ_OBJECT, default=None
    )


class _RunExecutor(_Executor):
    ACTION_NAME = "run"
    ACTION_INPUTS = _RunInputs
    ACTION_ICON = "Port"
    ACTION_DESCRIPTION = "Run"


class _UndeclaredExecutor(_Executor):
    ACTION_NAME = "undeclared"


def test_actions_builder_publishes_declared_executors_with_input_schema(
    tmp_path: Path,
) -> None:
    # Arrange
    class Integration(BaseIntegration):
        action_executors = [_RunExecutor, _UndeclaredExecutor]

    # Act
    actions = DEFINITIONS["actions"].build(Integration, tmp_path)

    # Assert
    assert actions is not None
    [action] = actions["actions"]
    assert action["name"] == "run"
    assert action["icon"] == "Port"
    assert action["inputs"]["required"] == ["message"]
    assert action["inputs"] == _RunInputs.model_json_schema()


def test_actions_builder_rejects_unsupported_input_formats(tmp_path: Path) -> None:
    # Arrange
    class DateInputs(AbstractActionInput):
        when: datetime

    class DateExecutor(_Executor):
        ACTION_NAME = "date"
        ACTION_INPUTS = DateInputs

    class Integration(BaseIntegration):
        action_executors = [DateExecutor]

    # Act / Assert
    with pytest.raises(ValueError, match="date-time"):
        DEFINITIONS["actions"].build(Integration, tmp_path)


def test_actions_builder_returns_none_without_declared_actions(tmp_path: Path) -> None:
    # Arrange
    class Integration(BaseIntegration):
        action_executors = [_UndeclaredExecutor]

    # Act / Assert
    assert DEFINITIONS["actions"].build(BaseIntegration, tmp_path) is None
    assert DEFINITIONS["actions"].build(Integration, tmp_path) is None


def test_factory_executor_builder_returns_none_by_default(tmp_path: Path) -> None:
    # Act / Assert
    assert DEFINITIONS["factory_executor"].build(BaseIntegration, tmp_path) is None


def test_factory_executor_builder_uses_the_integration_attribute(
    tmp_path: Path,
) -> None:
    # Arrange
    class ExecutorIntegration(BaseIntegration):
        factory_executor = FactoryExecutor(kind="demo", answer="plain")

    # Act
    definition = DEFINITIONS["factory_executor"].build(ExecutorIntegration, tmp_path)

    # Assert
    assert definition is not None
    assert definition["kind"] == "demo"


def test_port_app_config_builders_return_schemas(tmp_path: Path) -> None:
    # Act
    schema = DEFINITIONS["port_app_config"].build(DemoIntegration, tmp_path)
    ui = DEFINITIONS["port_app_config_ui"].build(DemoIntegration, tmp_path)

    # Assert
    assert schema is not None and "properties" in schema
    assert ui is not None and "demo" in ui["kinds"]


def test_content_hash_is_stable_across_key_order() -> None:
    # Act / Assert
    assert content_hash({"a": 1, "b": [1, 2]}) == content_hash({"b": [1, 2], "a": 1})
    assert content_hash({"a": 1}) != content_hash({"a": 2})
