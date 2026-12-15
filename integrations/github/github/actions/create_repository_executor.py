import re
from typing import Any, Final, Literal

import httpx
from loguru import logger
from pydantic import ConfigDict, Field, field_validator

from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun

from github.actions.abstract_github_executor import AbstractGithubExecutor
from github.actions.exceptions import CreateRepositoryError
from port_ocean.core.handlers.actions.action_input import AbstractActionInput

DEFAULT_REPOSITORY_VISIBILITY: Final = "private"
# GitHub answers 422 to a repository description containing control characters
# (newlines, tabs), so such a description is rejected before the request.
CONTROL_CHARACTERS_PATTERN = re.compile(r"[\x00-\x1f\x7f]")


class CreateRepositoryInputs(AbstractActionInput):
    model_config = ConfigDict(populate_by_name=True)
    org: str = Field(min_length=1)
    name: str = Field(min_length=1)
    visibility: Literal["public", "private"] = DEFAULT_REPOSITORY_VISIBILITY
    description: str | None = None
    autoInit: bool | None = None

    @field_validator("visibility", mode="before")
    @classmethod
    def default_blank_visibility(cls, value: Any) -> Any:
        # GitHub creates a PUBLIC repository when visibility is omitted, so a
        # blank value falls back to private instead of being dropped.
        if value is None or value == "":
            return DEFAULT_REPOSITORY_VISIBILITY
        return value

    @field_validator("description")
    @classmethod
    def reject_control_characters(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        if CONTROL_CHARACTERS_PATTERN.search(value):
            raise ValueError(
                "must not contain control characters such as newlines or tabs"
            )
        return value

    def to_api_payload(self) -> dict[str, Any]:
        # Never send the legacy `private` field; `visibility` alone decides it.
        payload: dict[str, Any] = {"name": self.name, "visibility": self.visibility}
        if self.description is not None:
            payload["description"] = self.description
        if self.autoInit is not None:
            payload["auto_init"] = self.autoInit
        return payload


class CreateRepositoryExecutor(AbstractGithubExecutor):
    ACTION_NAME = "create_repository"

    async def execute(self, run: IntegrationRun) -> None:
        inputs = CreateRepositoryInputs.from_execution_properties(
            run.execution_properties
        )

        rest_client = await self._get_rest_client(run)

        await ocean.port_client.post_run_log(
            run,
            f"Creating {inputs.visibility} repository '{inputs.name}' in {inputs.org}",
            status_label="Creating repository",
            should_raise=False,
        )

        try:
            repository = await rest_client.send_api_request(
                f"{rest_client.base_url}/orgs/{inputs.org}/repos",
                method="POST",
                json_data=inputs.to_api_payload(),
                ignore_default_errors=False,
            )
        except httpx.HTTPStatusError as e:
            raise CreateRepositoryError.from_response(
                e.response,
                f"Could not create repository '{inputs.name}' in {inputs.org}",
            )

        repository_id = repository.get("id")
        full_name = repository.get("full_name")
        html_url = repository.get("html_url")
        created_name = repository.get("name")
        if repository_id is None or not full_name or not html_url or not created_name:
            raise CreateRepositoryError(
                "Failed to create repository: GitHub returned an empty or incomplete response"
            )

        if repository.get("visibility") != inputs.visibility:
            raise CreateRepositoryError(
                f"Repository {full_name} was created with visibility "
                f"'{repository.get('visibility')}' instead of '{inputs.visibility}': {html_url}"
            )

        if (
            inputs.description is not None
            and repository.get("description") != inputs.description
        ):
            raise CreateRepositoryError(
                f"Repository {full_name} was created but GitHub did not store the "
                f"description that was sent: {html_url}"
            )

        # GitHub replaces characters it does not allow in repository names
        # (for example spaces become hyphens), so a different name is reported
        # rather than treated as a failure.
        message = f"Repository {full_name} created: {html_url}"
        if created_name != inputs.name:
            message += f" (GitHub renamed '{inputs.name}' to '{created_name}')"

        logger.info(
            f"Created repository {full_name}",
            repository_id=repository_id,
            html_url=html_url,
        )

        if isinstance(run, WorkflowNodeRun):
            run.output = {
                "repositoryId": str(repository_id),
                "repositoryFullName": full_name,
                "repositoryUrl": html_url,
            }

        await ocean.port_client.report_run_completed(
            run,
            success=True,
            message=message,
            status_label="Repository created",
        )
