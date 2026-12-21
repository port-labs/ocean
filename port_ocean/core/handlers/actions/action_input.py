from __future__ import annotations

from typing import Annotated, Any, Self

from pydantic import BaseModel, ConfigDict, ValidationError, WithJsonSchema

from port_ocean.config.base import sensitive_field as sensitive_field
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

JQ_OBJECT_FORMAT = "jqObject"

JqObject = Annotated[
    dict[str, Any], WithJsonSchema({"type": "object", "format": JQ_OBJECT_FORMAT})
]


class AbstractActionInput(BaseModel):
    """Base for action inputs validated from a run's execution properties."""

    model_config = ConfigDict(extra="ignore")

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
