from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from port_ocean.config.base import sensitive_field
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
    apiToken: str | None = sensitive_field(default=None)


class _StartInputs(AbstractActionInput):
    prompt: str
    agentId: str
    apiToken: str | None = sensitive_field(default=None)
    task: FactoryTaskEnvelope | None = None


class _ResumeInputs(AbstractActionInput):
    prompt: str
    sessionId: str


class _PlainTokenInputs(AbstractActionInput):
    prompt: str
    sessionId: str | None = None
    agentId: str | None = None
    apiToken: str | None = None


class _RequiredTokenInputs(AbstractActionInput):
    prompt: str
    sessionId: str | None = None
    agentId: str
    apiToken: str = sensitive_field()


class _CancelInputs(AbstractActionInput):
    sessionId: str


class _StartExecutor(_Executor):
    ACTION_NAME = "start_session"
    ACTION_INPUTS = _StartInputs


class _ResumeExecutor(_Executor):
    ACTION_NAME = "resume_session"
    ACTION_INPUTS = _ResumeInputs


class _CancelExecutor(_Executor):
    ACTION_NAME = "cancel_session"
    ACTION_INPUTS = _CancelInputs


class _PlainTokenExecutor(_Executor):
    ACTION_NAME = "plain_token"
    ACTION_INPUTS = _PlainTokenInputs


class _RequiredTokenExecutor(_Executor):
    ACTION_NAME = "required_token"
    ACTION_INPUTS = _RequiredTokenInputs


class _ReservedSettings(BaseModel):
    prompt: str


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
    settings = definition["settingsSchema"]["properties"]
    assert set(settings) == {"agentId", "apiToken"}
    assert settings["apiToken"]["sensitive"] is True
    assert definition["settingsSchema"]["required"] == ["agentId"]
    assert definition["instructions"] == "Report with the Port MCP"


def test_resume_defaults_to_start_and_cancel_is_left_out() -> None:
    # Act
    definition = _published(FactoryExecutor(title="Demo", start=_PlainTokenExecutor))

    # Assert
    start = {"name": "plain_token"}
    assert definition["actions"] == {"start": start, "resume": start}


def test_settings_schema_is_an_empty_object_without_settings() -> None:
    # Act
    schema = FactoryExecutor(title="Demo", start=_PlainTokenExecutor).settings_schema()

    # Assert
    assert schema == {"type": "object", "properties": {}}


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"start": _CancelExecutor}, "'cancel_session' must have a 'prompt' input"),
        ({"start": _StartExecutor}, "'start_session' must have a 'sessionId' input"),
        (
            {"start": _StartExecutor, "resume": _CancelExecutor},
            "'cancel_session' must have a 'prompt' input",
        ),
        (
            {
                "start": _PlainTokenExecutor,
                "cancel": _StartExecutor,
            },
            "'start_session' must have a 'sessionId' input",
        ),
        (
            {"start": _ResumeExecutor, "settings": _Settings},
            "'resume_session' must have a 'agentId' input",
        ),
        (
            {"start": _PlainTokenExecutor, "settings": _Settings},
            "The 'apiToken' input of action 'plain_token' must be sensitive",
        ),
        (
            {"start": _PlainTokenExecutor, "settings": _ReservedSettings},
            "have the name of a factory input",
        ),
        (
            {"start": _ResumeExecutor},
            r"'resume_session' requires \['sessionId'\]",
        ),
        (
            {"start": _RequiredTokenExecutor, "settings": _Settings},
            r"'required_token' requires \['apiToken'\]",
        ),
        (
            {
                "start": _StartExecutor,
                "resume": _RequiredTokenExecutor,
                "settings": _Settings,
            },
            r"'required_token' requires \['apiToken'\]",
        ),
        (
            {"start": _PlainTokenExecutor, "cancel": _ResumeExecutor},
            r"'resume_session' requires \['prompt'\]",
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
    fields: dict[str, Any] = {
        "title": "Demo",
        "start": _PlainTokenExecutor,
        **overrides,
    }

    # Act / Assert
    with pytest.raises(ValidationError):
        FactoryExecutor(**fields)
