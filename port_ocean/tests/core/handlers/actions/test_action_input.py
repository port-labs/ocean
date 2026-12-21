from datetime import datetime

import pytest
from pydantic import Field, ValidationError

from port_ocean.config.base import SchemaFormat, formatted_field
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.exceptions.execution_manager import InvalidActionParametersError


class SampleInputs(AbstractActionInput):
    name: str = Field(min_length=1)


def test_from_execution_properties_success() -> None:
    inputs = SampleInputs.from_execution_properties({"name": "hello"})
    assert inputs.name == "hello"


def test_from_execution_properties_ignores_extra_fields() -> None:
    inputs = SampleInputs.from_execution_properties({"name": "hello", "extra": 1})
    assert inputs.name == "hello"


def test_from_execution_properties_raises_invalid_action_parameters() -> None:
    with pytest.raises(InvalidActionParametersError, match="name"):
        SampleInputs.from_execution_properties({})


def test_format_validation_error_joins_field_messages() -> None:
    with pytest.raises(InvalidActionParametersError) as exc_info:
        SampleInputs.from_execution_properties({"name": ""})
    message = str(exc_info.value)
    assert "name" in message


def test_format_validation_error_helper() -> None:
    with pytest.raises(ValidationError) as exc_info:
        SampleInputs.model_validate({})
    formatted = AbstractActionInput.format_validation_error(exc_info.value)
    assert "name" in formatted


def test_definition_rejects_unsupported_schema_formats() -> None:
    # Act / Assert
    with pytest.raises(ValueError, match="date-time"):

        class DateInputs(AbstractActionInput):
            when: datetime


def test_definition_accepts_supported_schema_formats() -> None:
    # Act
    class Inputs(AbstractActionInput):
        payload: dict[str, object] = formatted_field(SchemaFormat.JQ_OBJECT)

    # Assert
    assert Inputs.model_json_schema()["properties"]["payload"]["format"] == "jqObject"
