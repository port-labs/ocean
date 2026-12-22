import pytest

from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.exceptions.execution_manager import InvalidActionParametersError


class _SampleInput(AbstractActionInput):
    name: str


class TestAbstractActionInput:
    def test_from_execution_properties(self) -> None:
        inputs = _SampleInput.from_execution_properties({"name": "test"})
        assert inputs.name == "test"

    def test_from_execution_properties_raises_on_validation_error(self) -> None:
        with pytest.raises(InvalidActionParametersError, match="name"):
            _SampleInput.from_execution_properties({})

    def test_ignores_unknown_execution_properties(self) -> None:
        inputs = _SampleInput.from_execution_properties(
            {"name": "test", "unexpectedField": "ignored"}
        )
        assert inputs.name == "test"
