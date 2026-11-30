from pydantic import ConfigDict, Field, field_validator

from azure_integration.foundry.core.exporters.project_exporter import (
    foundry_project_from_arm_id,
)
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.exceptions.execution_manager import ActionExecutionError


class AbstractFoundryActionInput(AbstractActionInput):
    model_config = ConfigDict(strict=True)

    projectEndpoint: str = Field(min_length=1)

    @field_validator("projectEndpoint")
    @classmethod
    def _normalize_project_endpoint(cls, value: str) -> str:
        return value.strip().rstrip("/")


class AbstractFoundryInvokeInput(AbstractActionInput):
    """Invoke actions take a project ARM id; data-plane URL is derived locally."""

    model_config = ConfigDict(strict=True)

    projectArmId: str = Field(min_length=1)

    @field_validator("projectArmId")
    @classmethod
    def _normalize_project_arm_id(cls, value: str) -> str:
        return value.strip()

    @property
    def project_endpoint(self) -> str:
        project = foundry_project_from_arm_id(self.projectArmId)
        if project is None:
            raise ActionExecutionError(
                f"Invalid Foundry projectArmId: {self.projectArmId}"
            )
        return project.endpoint.rstrip("/")
