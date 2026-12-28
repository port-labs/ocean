from typing import Any, Literal

import httpx
from loguru import logger
from pydantic.v1 import BaseModel, Field, ValidationError, validator
from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun, WorkflowNodeRun

from gitlab.actions.abstract_gitlab_executor import AbstractGitlabExecutor
from gitlab.helpers.exceptions import (
    GitlabMergeMergeRequestError,
    MissingExecutionPropertyError,
)


class MergeMergeRequestInput(BaseModel):
    project_id: str = Field(..., alias="projectId", min_length=1)
    merge_request_iid: str = Field(..., alias="mergeRequestIid", min_length=1)
    merge_commit_message: str | None = Field(None, alias="mergeCommitMessage")
    squash: bool | None = None
    squash_commit_message: str | None = Field(None, alias="squashCommitMessage")
    should_remove_source_branch: bool | None = Field(
        None, alias="shouldRemoveSourceBranch"
    )
    sha: str | None = None

    class Config:
        extra = "ignore"
        anystr_strip_whitespace = True

    @validator("merge_commit_message", "squash_commit_message", "sha")
    def blank_as_none(cls, value: str | None) -> str | None:
        return value or None

    @classmethod
    def from_execution_properties(
        cls, execution_properties: dict[str, Any]
    ) -> "MergeMergeRequestInput":
        try:
            return cls.parse_obj(execution_properties)
        except ValidationError as error:
            raise MissingExecutionPropertyError(str(error)) from error

    def to_gitlab_payload(self) -> dict[str, Any]:
        """Request body for the merge call; the project and IID go in the URL."""
        return self.dict(exclude={"project_id", "merge_request_iid"}, exclude_none=True)


class MergedMergeRequest(BaseModel):
    iid: int
    web_url: str
    state: Literal["merged"]
    merge_commit_sha: str | None = None
    squash_commit_sha: str | None = None

    class Config:
        extra = "ignore"

    @classmethod
    def from_response(cls, response: dict[str, Any]) -> "MergedMergeRequest":
        try:
            return cls.parse_obj(response)
        except ValidationError as error:
            raise GitlabMergeMergeRequestError(
                f"Failed to merge merge request: GitLab returned an unexpected response: {error}"
            ) from error


class MergeMergeRequestExecutor(AbstractGitlabExecutor):
    ACTION_NAME = "merge_merge_request"
    WEBHOOK_PROCESSOR_CLASS = None

    async def _get_partition_key(self, run: IntegrationRun) -> str | None:
        project_id = run.execution_properties.get("projectId")
        merge_request_iid = run.execution_properties.get("mergeRequestIid")
        if not project_id or not merge_request_iid:
            return None
        return f"{project_id}/{merge_request_iid}"

    async def execute(self, run: IntegrationRun) -> None:
        inputs = MergeMergeRequestInput.from_execution_properties(
            run.execution_properties
        )

        await ocean.port_client.post_run_log(
            run,
            f"Merging merge request !{inputs.merge_request_iid} in project {inputs.project_id}",
            status_label="Merging MR",
            should_raise=False,
        )

        async with self._api_client_for_run(run) as api_client:
            try:
                response = await api_client.merge_merge_request(
                    inputs.project_id,
                    inputs.merge_request_iid,
                    inputs.to_gitlab_payload(),
                )
            except httpx.HTTPStatusError as e:
                raise GitlabMergeMergeRequestError.from_response(
                    e.response,
                    f"Could not merge merge request !{inputs.merge_request_iid} "
                    f"in project '{inputs.project_id}'",
                )

        merge_request = MergedMergeRequest.from_response(response)

        if isinstance(run, WorkflowNodeRun):
            run.output = {
                "mergeRequestIid": str(merge_request.iid),
                "mergeRequestUrl": merge_request.web_url,
                "mergeCommitSha": merge_request.merge_commit_sha
                or merge_request.squash_commit_sha,
            }

        await ocean.port_client.report_run_completed(
            run,
            success=True,
            message=f"Merged merge request: {merge_request.web_url}",
            status_label="MR merged",
        )
        logger.info(
            f"Merged merge request !{merge_request.iid} in project {inputs.project_id}",
            project=inputs.project_id,
            merge_request_iid=merge_request.iid,
            web_url=merge_request.web_url,
        )
