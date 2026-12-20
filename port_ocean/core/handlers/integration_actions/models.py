"""Pydantic models of the ``actions.json`` integration definition.

The document carries the action slice of an integration's ``.port/spec.json``
(``actionsProcessingEnabled`` and ``actions``) as its own versioned artifact.
"""

from typing import Any

from pydantic.v1 import BaseModel, Extra, Field, validator


class IntegrationActionInput(BaseModel):
    name: str = Field(title="Name", description="Input key sent to the executor.")
    title: str = Field(title="Title", description="Human-readable input title.")
    type: str = Field(
        title="Type",
        description="Input type, for example string, boolean, number, array, object or jqObject.",
    )
    description: str | None = Field(
        default=None, title="Description", description="Help text for the input."
    )
    required: bool | None = Field(
        default=None, title="Required", description="Whether the input is required."
    )
    default: Any | None = Field(
        default=None, title="Default", description="Default value of the input."
    )
    format: str | None = Field(
        default=None, title="Format", description="Optional format hint."
    )
    sensitive: bool | None = Field(
        default=None,
        title="Sensitive",
        description="Whether the input may be filled with an org secret.",
    )
    enum: list[Any] | None = Field(
        default=None, title="Enum", description="Allowed values of the input."
    )
    items: dict[str, Any] | None = Field(
        default=None, title="Items", description="Item schema for array inputs."
    )

    class Config:
        extra = Extra.allow


class IntegrationAction(BaseModel):
    name: str = Field(title="Name", description="Unique action name.")
    icon: str = Field(title="Icon", description="Icon of the action.")
    description: str = Field(title="Description", description="What the action does.")
    inputs: list[IntegrationActionInput] = Field(
        default_factory=list,
        title="Inputs",
        description="Inputs the action accepts.",
    )
    allowed_execution_identities: list[str] | None = Field(
        default=None,
        alias="allowedExecutionIdentities",
        title="Allowed execution identities",
        description="Identity kinds the action may run as, for example actor or service_account.",
    )

    @validator("inputs")
    def _unique_input_names(
        cls, inputs: list[IntegrationActionInput]
    ) -> list[IntegrationActionInput]:
        names = [item.name for item in inputs]
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            raise ValueError(f"duplicate input names: {', '.join(duplicates)}")
        return inputs

    class Config:
        allow_population_by_field_name = True
        extra = Extra.allow


class IntegrationActionsDocument(BaseModel):
    actions_processing_enabled: bool = Field(
        default=True,
        alias="actionsProcessingEnabled",
        title="Actions processing enabled",
        description="Whether the integration processes actions.",
    )
    actions: list[IntegrationAction] = Field(
        default_factory=list,
        title="Actions",
        description="Actions the integration exposes.",
    )

    @validator("actions")
    def _unique_action_names(
        cls, actions: list[IntegrationAction]
    ) -> list[IntegrationAction]:
        names = [action.name for action in actions]
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            raise ValueError(f"duplicate action names: {', '.join(duplicates)}")
        return actions

    def to_definition(self) -> dict[str, Any]:
        return self.dict(by_alias=True, exclude_none=True)

    class Config:
        allow_population_by_field_name = True
        extra = Extra.forbid
