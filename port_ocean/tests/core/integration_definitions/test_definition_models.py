import pytest
from pydantic.v1 import ValidationError

from port_ocean.config.base import (
    SchemaFormat,
    formatted_field,
    sensitive_field,
)
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.handlers.factory_executor.models import FactoryExecutor


def _executor(**overrides: object) -> dict[str, object]:
    return {"kind": "claude_managed_agent", "answer": "structured", **overrides}


def test_factory_executor_roundtrips_with_aliases() -> None:
    # Arrange
    raw = _executor(
        endedWithoutReport="Agent ended without a report",
        sessionUrlKeys=["session_url"],
        behavior={
            "validate": [
                {"type": "execution_identity_service_account"},
                {
                    "type": "installation_resolve",
                    "gateway": "claude",
                    "integrationTitle": "Claude",
                },
            ],
            "continueSession": {"sessionProperties": ["session_id"]},
        },
    )

    # Act
    definition = FactoryExecutor.parse_obj(raw).to_definition()

    # Assert
    assert definition["endedWithoutReport"] == "Agent ended without a report"
    assert definition["behavior"]["continueSession"]["sessionProperties"] == [
        "session_id"
    ]
    assert [rule["type"] for rule in definition["behavior"]["validate"]] == [
        "execution_identity_service_account",
        "installation_resolve",
    ]
    assert FactoryExecutor.parse_obj(definition).to_definition() == definition


def test_factory_executor_rejects_unknown_rule_type() -> None:
    # Act / Assert
    with pytest.raises(ValidationError):
        FactoryExecutor.parse_obj(_executor(behavior={"validate": [{"type": "nope"}]}))


def test_factory_executor_rejects_unknown_answer_mode() -> None:
    # Act / Assert
    with pytest.raises(ValidationError):
        FactoryExecutor.parse_obj(_executor(answer="loud"))


def test_factory_executor_schema_titles_come_from_field_names() -> None:
    # Act
    properties = FactoryExecutor.schema()["properties"]

    # Assert
    assert properties["endedWithoutReport"]["title"] == "Ended without report"


def test_formatted_field_sets_schema_format() -> None:
    # Arrange
    class Inputs(AbstractActionInput):
        payload: dict[str, object] = formatted_field(SchemaFormat.JQ_OBJECT)
        config: dict[str, object] | None = formatted_field(
            SchemaFormat.JQ_OBJECT, default=None
        )

    # Act
    schema = Inputs.model_json_schema()

    # Assert
    assert schema["properties"]["payload"]["type"] == "object"
    assert schema["properties"]["payload"]["format"] == "jqObject"
    assert schema["properties"]["config"]["format"] == "jqObject"
    assert schema["required"] == ["payload"]
    assert Inputs.model_validate({"payload": {"a": 1}}).payload == {"a": 1}


def test_sensitive_field_marks_action_input_schema_as_sensitive() -> None:
    # Arrange
    class Inputs(AbstractActionInput):
        token: str | None = sensitive_field(default=None)

    # Act
    schema = Inputs.model_json_schema()

    # Assert
    assert schema["properties"]["token"]["sensitive"] is True
    assert "required" not in schema
