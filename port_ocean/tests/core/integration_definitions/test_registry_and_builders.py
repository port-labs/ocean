import json
from pathlib import Path
from typing import Any, Literal

import pytest
from pydantic.v1 import Field

from port_ocean.core.integration_definitions.registry import (
    DEFINITIONS,
    select_definitions,
)
from port_ocean.core.integration_definitions.spec import SpecDefinition
from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor
from port_ocean.config.base import SchemaFormat, formatted_field
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.handlers.actions.definition import ActionsDefinition
from port_ocean.core.handlers.factory_executor.definition import (
    FactoryExecutorDefinition,
)
from port_ocean.core.handlers.factory_executor.models import (
    FactoryAction,
    FactoryExecutor,
)
from port_ocean.core.handlers.factory_executor.task import FactoryTaskEnvelope
from port_ocean.core.integrations.base import BaseIntegration
from port_ocean.core.models import IntegrationRun
from port_ocean.core.handlers.port_app_config.api import APIPortAppConfig
from port_ocean.core.handlers.port_app_config.definition import (
    PortAppConfigDefinition,
    PortAppConfigUiDefinition,
)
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
                "icon": "Demo",
                "configurations": [],
            }
        )
    )
    (tmp_path / "pyproject.toml").write_text(
        '[tool.poetry]\nname = "demo"\nversion = "1.2.3"\n'
    )
    return tmp_path


def test_spec_builder_requires_a_pyproject(tmp_path: Path) -> None:
    # Arrange
    (tmp_path / ".port").mkdir()
    (tmp_path / ".port" / "spec.json").write_text("{}")

    # Act / Assert
    with pytest.raises(FileNotFoundError, match="pyproject.toml"):
        SpecDefinition.build(BaseIntegration, tmp_path)


def test_select_definitions_defaults_to_all() -> None:
    # Act / Assert
    assert [d.TYPE for d in select_definitions()] == list(DEFINITIONS)


def test_select_definitions_filters_and_rejects_unknown() -> None:
    # Act / Assert
    assert [d.TYPE for d in select_definitions(["actions"])] == ["actions"]
    with pytest.raises(ValueError, match="nope"):
        select_definitions(["nope"])


def test_spec_builder_adds_type_and_version(integration_dir: Path) -> None:
    # Act
    spec = SpecDefinition.build(BaseIntegration, integration_dir)

    # Assert
    assert spec is not None
    assert spec.type == "demo"
    assert spec.version == "1.2.3"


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


class _BareExecutor(_Executor):
    ACTION_NAME = "bare"


def test_actions_builder_publishes_every_executor(tmp_path: Path) -> None:
    # Arrange
    class Integration(BaseIntegration):
        action_executors = [_RunExecutor, _BareExecutor]

    # Act
    actions = ActionsDefinition.build(Integration, tmp_path)

    # Assert
    assert actions is not None
    run, bare = actions.to_json_dict()["actions"]
    assert run == {
        "name": "run",
        "icon": "Port",
        "description": "Run",
        "inputs": _RunInputs.model_json_schema(),
    }
    assert bare == {
        "name": "bare",
        "inputs": {"title": "DefaultActionInputs", "type": "object", "properties": {}},
    }


def test_actions_builder_returns_none_without_executors(tmp_path: Path) -> None:
    # Act / Assert
    assert ActionsDefinition.build(BaseIntegration, tmp_path) is None


class _TaskInputs(AbstractActionInput):
    task: FactoryTaskEnvelope


class _StartExecutor(_Executor):
    ACTION_NAME = "start"
    ACTION_INPUTS = _TaskInputs


def test_factory_executor_builder_returns_none_by_default(tmp_path: Path) -> None:
    # Act / Assert
    assert FactoryExecutorDefinition.build(BaseIntegration, tmp_path) is None


def test_factory_executor_builder_publishes_the_contract(tmp_path: Path) -> None:
    # Arrange
    class ExecutorIntegration(BaseIntegration):
        factory_executor = FactoryExecutor(
            title="Demo", start=FactoryAction(executor=_StartExecutor)
        )
        action_executors = [_StartExecutor]

    # Act
    definition = FactoryExecutorDefinition.build(ExecutorIntegration, tmp_path)

    # Assert
    assert definition is not None
    assert definition.actions.start.name == "start"


def test_factory_executor_builder_requires_actions_to_be_listed(
    tmp_path: Path,
) -> None:
    # Arrange
    class ExecutorIntegration(BaseIntegration):
        factory_executor = FactoryExecutor(
            title="Demo", start=FactoryAction(executor=_StartExecutor)
        )

    # Act / Assert
    with pytest.raises(ValueError, match="action_executors"):
        FactoryExecutorDefinition.build(ExecutorIntegration, tmp_path)


def test_port_app_config_builders_return_schemas(tmp_path: Path) -> None:
    # Act
    schema = PortAppConfigDefinition.build(DemoIntegration, tmp_path)
    ui = PortAppConfigUiDefinition.build(DemoIntegration, tmp_path)

    # Assert
    assert schema is not None and schema.properties
    assert ui is not None and "demo" in ui.kinds


def test_port_app_config_builders_skip_the_default_config_class(
    tmp_path: Path,
) -> None:
    # Act / Assert
    assert PortAppConfigDefinition.build(BaseIntegration, tmp_path) is None
    assert PortAppConfigUiDefinition.build(BaseIntegration, tmp_path) is None
