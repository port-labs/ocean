from typing import Any, Final, Literal

import httpx
from loguru import logger
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun

from github.actions.abstract_github_executor import AbstractGithubExecutor
from github.actions.exceptions import CreateRepositoryError
from port_ocean.core.handlers.actions.action_input import AbstractActionInput

DEFAULT_REPOSITORY_VISIBILITY: Final = "private"


class CreateRepositoryInputs(AbstractActionInput):
    model_config = ConfigDict(populate_by_name=True)
    # An organization login holds only letters, digits and hyphens. Anything
    # else (such as `..` or `/`) could change the path of the create request.
    org: str = Field(min_length=1, max_length=39, pattern=r"^[A-Za-z0-9-]+$")
    name: str = Field(min_length=1)
    visibility: Literal["public", "private"] = DEFAULT_REPOSITORY_VISIBILITY
    # GitHub answers 422 to a description containing control characters
    # (newlines, tabs), so such a description is rejected before the request.
    description: str | None = Field(default=None, pattern=r"^[^\x00-\x1f\x7f]*$")
    auto_init: bool | None = Field(default=None, alias="autoInit")

    def to_api_payload(self) -> dict[str, Any]:
        # Never send the legacy `private` field; `visibility` alone decides it.
        payload: dict[str, Any] = {"name": self.name, "visibility": self.visibility}
        if self.description is not None:
            payload["description"] = self.description
        if self.auto_init is not None:
            payload["auto_init"] = self.auto_init
        return payload


class CreatedRepository(BaseModel):
    id: int
    name: str = Field(min_length=1)
    full_name: str = Field(min_length=1)
    html_url: str = Field(min_length=1)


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
            response = await rest_client.send_api_request(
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

        try:
            created = CreatedRepository.model_validate(response)
        except ValidationError as e:
            raise CreateRepositoryError(
                "Failed to create repository: GitHub returned an empty or incomplete response"
            ) from e

        # GitHub replaces characters it does not allow in repository names
        # (for example spaces become hyphens), so a different name is reported
        # rather than treated as a failure.
        message = f"Repository {created.full_name} created: {created.html_url}"
        if created.name != inputs.name:
            message += f" (GitHub renamed '{inputs.name}' to '{created.name}')"

        logger.info(
            f"Created repository {created.full_name}",
            repository_id=created.id,
            html_url=created.html_url,
        )

        if isinstance(run, WorkflowNodeRun):
            run.output = {
                "repositoryId": str(created.id),
                "repositoryFullName": created.full_name,
                "repositoryUrl": created.html_url,
            }

        await ocean.port_client.report_run_completed(
            run,
            success=True,
            message=message,
            status_label="Repository created",
        )
