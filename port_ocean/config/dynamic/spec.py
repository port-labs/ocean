"""The shape of a committed ``.port/spec.json`` entry.

Every reader of a spec parses it through these models, so the shape an author
declares with ``config_field`` and the shape a committed file must have are one
rule and not two.
"""

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Configuration(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str
    type: str
    required: bool = False
    default: Optional[Any] = None
    sensitive: bool = False


class DependencyWhen(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    equals: str | None = None
    in_: list[str] | None = Field(default=None, alias="in")

    @model_validator(mode="after")
    def _exactly_one_operator(self) -> "DependencyWhen":
        """One rule for every consumer of a dependency.

        Port drives conditional-required from this, and a ``when`` with neither
        operator matches nothing, so the setting it governs would never become
        required. The scaffold reads one or the other directly.
        """
        if (self.equals is None) == (self.in_ is None):
            raise ValueError(
                "a dependency's when needs exactly one of equals or in, "
                f"got equals={self.equals!r} and in={self.in_!r}"
            )
        return self


class DependencyThen(BaseModel):
    required: bool


class SettingDependency(BaseModel):
    on: str
    when: DependencyWhen
    then: DependencyThen
