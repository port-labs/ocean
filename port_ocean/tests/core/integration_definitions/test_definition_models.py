from port_ocean.config.base import (
    SchemaFormat,
    formatted_field,
    sensitive_field,
)
from port_ocean.core.handlers.actions.action_input import AbstractActionInput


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
