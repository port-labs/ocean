from __future__ import annotations

from typing import Any, Self

from pydantic import BaseModel, ConfigDict, ValidationError

from port_ocean.exceptions.execution_manager import InvalidActionParametersError


class AbstractActionInput(BaseModel):
    """Base for action inputs validated from a run's execution properties."""

    model_config = ConfigDict(extra="ignore")

    @classmethod
    def json_properties(cls) -> dict[str, Any]:
        return cls.model_json_schema().get("properties", {})

    @classmethod
    def json_required(cls) -> set[str]:
        return set(cls.model_json_schema().get("required", []))

    @classmethod
    def from_execution_properties(cls, execution_properties: dict[str, Any]) -> Self:
        try:
            return cls.model_validate(execution_properties)
        except ValidationError as error:
            raise InvalidActionParametersError(
                cls.format_validation_error(error)
            ) from error

    @staticmethod
    def format_validation_error(error: ValidationError) -> str:
        messages = [
            f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}"
            for err in error.errors()
        ]
        return "; ".join(messages)


class DefaultActionInputs(AbstractActionInput):
    pass
