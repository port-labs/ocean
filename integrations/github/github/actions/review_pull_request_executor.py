from pydantic import ConfigDict
from typing import Any, Literal

import httpx
from loguru import logger
from pydantic import model_validator

from port_ocean.context.ocean import ocean
from port_ocean.core.models import IntegrationRun

from github.actions.abstract_github_executor import AbstractGithubExecutor
from github.actions.exceptions import ReviewPullRequestError
from port_ocean.core.handlers.actions.action_input import AbstractActionInput


class ReviewPullRequestInputs(AbstractActionInput):
    model_config = ConfigDict(populate_by_name=True)
    org: str
    repo: str
    prNumber: int
    event: Literal["APPROVE", "REQUEST_CHANGES", "COMMENT"]
    body: str | None = None

    @model_validator(mode="after")
    def check_body_required_for_event(self) -> "ReviewPullRequestInputs":
        if self.event in ("REQUEST_CHANGES", "COMMENT") and not self.body:
            raise ValueError(f"body is required when event is {self.event}")
        return self

    def to_api_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"event": self.event}
        if self.body:
            payload["body"] = self.body
        return payload


class ReviewPullRequestExecutor(AbstractGithubExecutor):
    ACTION_NAME = "review_pull_request"

    async def execute(self, run: IntegrationRun) -> None:
        inputs = ReviewPullRequestInputs.from_execution_properties(
            run.execution_properties
        )

        rest_client = await self._get_rest_client(run)

        await ocean.port_client.post_run_log(
            run,
            f"Submitting {inputs.event} review on pull request #{inputs.prNumber} in {inputs.org}/{inputs.repo}",
            status_label="Submitting review",
            should_raise=False,
        )

        try:
            result = await rest_client.send_api_request(
                f"{rest_client.base_url}/repos/{inputs.org}/{inputs.repo}/pulls/{inputs.prNumber}/reviews",
                method="POST",
                json_data=inputs.to_api_payload(),
                ignore_default_errors=False,
            )
        except httpx.HTTPStatusError as e:
            raise ReviewPullRequestError.from_response(
                e.response,
                f"Could not submit review on pull request #{inputs.prNumber} in {inputs.org}/{inputs.repo}",
            )

        review_id = result.get("id")
        if review_id is None:
            raise ReviewPullRequestError(
                "Failed to submit review: GitHub returned an empty or incomplete response"
            )

        logger.info(
            f"Submitted {inputs.event} review on pull request #{inputs.prNumber} in {inputs.org}/{inputs.repo}",
            pr_number=inputs.prNumber,
            review_id=review_id,
        )

        await ocean.port_client.report_run_completed(
            run,
            success=True,
            message=f"Review ({inputs.event}) submitted on pull request #{inputs.prNumber}: {result['html_url']}",
            status_label="Review submitted",
        )
