from __future__ import annotations

from typing import Any, Self

from pydantic import BaseModel, ConfigDict, ValidationError

from port_ocean.config.base import SchemaFormat
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

_SUPPORTED_FORMATS = {schema_format.value for schema_format in SchemaFormat}


def _schema_formats(schema: Any) -> set[str]:
    if isinstance(schema, list):
        return set().union(*map(_schema_formats, schema))
    if not isinstance(schema, dict):
        return set()
    own = {schema["format"]} if isinstance(schema.get("format"), str) else set()
    return own.union(*map(_schema_formats, schema.values()))


class AbstractActionInput(BaseModel):
    """Base for action inputs validated from a run's execution properties.

    Subclasses are published as JSON schema, so a field whose schema carries a
    format other than a ``SchemaFormat`` (for example a ``datetime``) is rejected
    when the class is defined.
    """

    model_config = ConfigDict(extra="ignore")

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        if not cls.__pydantic_complete__:
            return
        unsupported = _schema_formats(cls.model_json_schema()) - _SUPPORTED_FORMATS
        if unsupported:
            raise ValueError(
                f"{cls.__name__} uses unsupported input formats: "
                f"{', '.join(sorted(unsupported))}"
            )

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
