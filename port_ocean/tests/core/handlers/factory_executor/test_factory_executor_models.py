from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.handlers.factory_executor.definition import (
    FactoryExecutorDefinition,
)
from port_ocean.core.handlers.factory_executor.models import FactoryExecutor
from port_ocean.core.handlers.factory_executor.task import FactoryTaskEnvelope
from port_ocean.core.integrations.base import BaseIntegration
from port_ocean.core.models import IntegrationRun


class _Executor(AbstractExecutor):
    async def is_close_to_rate_limit(self, run: IntegrationRun) -> bool:
        return False

    async def get_remaining_seconds_until_rate_limit(
        self, run: IntegrationRun
    ) -> float:
        return 0

    async def execute(self, run: IntegrationRun) -> None:
        pass


class _Settings(BaseModel):
    agentId: str
    model: str | None = None


class _TaskInputs(AbstractActionInput):
    task: FactoryTaskEnvelope
    settings: _Settings


class _TaskOnlyInputs(AbstractActionInput):
    task: FactoryTaskEnvelope


class _CancelInputs(AbstractActionInput):
    sessionId: str


class _StartExecutor(_Executor):
    ACTION_NAME = "start_session"
    ACTION_INPUTS = _TaskInputs


class _ResumeExecutor(_Executor):
    ACTION_NAME = "resume_session"
    ACTION_INPUTS = _TaskOnlyInputs


class _CancelExecutor(_Executor):
    ACTION_NAME = "cancel_session"
    ACTION_INPUTS = _CancelInputs


def _published(contract: FactoryExecutor) -> dict[str, Any]:
    class Integration(BaseIntegration):
        factory_executor = contract
        action_executors = contract.executors

    definition = FactoryExecutorDefinition.build(Integration, Path())
    assert definition is not None
    return definition.to_json_dict()


def test_definition_names_the_actions_and_publishes_the_settings() -> None:
    # Arrange
    executor = FactoryExecutor(
        title="Demo",
        start=_StartExecutor,
        resume=_ResumeExecutor,
        cancel=_CancelExecutor,
        settings=_Settings,
        instructions="Report with the Port MCP",
    )

    # Act
    definition = _published(executor)

    # Assert
    assert definition["actions"] == {
        "start": {"name": "start_session"},
        "resume": {"name": "resume_session"},
        "cancel": {"name": "cancel_session"},
    }
    assert set(definition["settingsSchema"]["properties"]) == {"agentId", "model"}
    assert definition["settingsSchema"]["required"] == ["agentId"]
    assert definition["instructions"] == "Report with the Port MCP"


def test_resume_defaults_to_start_and_cancel_is_left_out() -> None:
    # Act
    definition = _published(FactoryExecutor(title="Demo", start=_StartExecutor))

    # Assert
    start = {"name": "start_session"}
    assert definition["actions"] == {"start": start, "resume": start}


def test_settings_schema_is_an_empty_object_without_settings() -> None:
    # Act
    schema = FactoryExecutor(title="Demo", start=_StartExecutor).settings_schema()

    # Assert
    assert schema == {"type": "object", "properties": {}}


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"start": _CancelExecutor}, "'cancel_session' must have a 'task' input"),
        (
            {"start": _StartExecutor, "resume": _CancelExecutor},
            "'cancel_session' must have a 'task' input",
        ),
        (
            {"start": _StartExecutor, "cancel": _ResumeExecutor},
            "'resume_session' must have a 'sessionId' input",
        ),
        (
            {"start": _ResumeExecutor, "settings": _Settings},
            "'resume_session' must have a 'settings' input",
        ),
    ],
)
def test_actions_must_accept_what_the_factory_sends(
    fields: dict[str, Any], message: str
) -> None:
    # Act / Assert
    with pytest.raises(ValueError, match=message):
        FactoryExecutor(title="Demo", **fields)


@pytest.mark.parametrize("overrides", [{"unknown": 1}, {"title": None}, {"start": "x"}])
def test_rejects_invalid_fields(overrides: dict[str, Any]) -> None:
    # Arrange
    fields: dict[str, Any] = {"title": "Demo", "start": _StartExecutor, **overrides}

    # Act / Assert
    with pytest.raises(ValidationError):
        FactoryExecutor(**fields)
