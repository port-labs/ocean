from typing import Self

import httpx
from loguru import logger
from pydantic import model_validator

from port_ocean.context.ocean import ocean
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.models import IntegrationRun

from github.actions.abstract_github_executor import AbstractGithubExecutor
from github.actions.exceptions import CancelWorkflowRunError
from github.clients.http.rest_client import GithubRestClient

CANCELLING_STATUS_LABEL = "Cancelling run"
CANCEL_REQUESTED_STATUS_LABEL = "Cancel requested"
NOT_CANCELLABLE_STATUS_LABEL = "Cannot cancel"


class CancelWorkflowRunInputs(AbstractActionInput):
    # The sessionId dispatch_workflow returns: "{org}/{repo}/{run_id}".
    sessionId: str

    @model_validator(mode="after")
    def check_session_id(self) -> Self:
        parts = self.sessionId.split("/")
        if len(parts) != 3 or not all(parts) or not parts[2].isdigit():
            raise ValueError(
                f"sessionId must be '{{org}}/{{repo}}/{{run_id}}', got '{self.sessionId}'"
            )
        return self

    @property
    def org(self) -> str:
        return self.sessionId.split("/")[0]

    @property
    def repo(self) -> str:
        return self.sessionId.split("/")[1]

    @property
    def run_id(self) -> str:
        return self.sessionId.split("/")[2]


class CancelWorkflowRunExecutor(AbstractGithubExecutor):
    ACTION_NAME = "cancel_workflow_run"

    async def _get_rest_client(self, run: IntegrationRun) -> GithubRestClient:
        inputs = CancelWorkflowRunInputs.from_execution_properties(
            run.execution_properties
        )
        return await self._rest_client_for_org(run, inputs.org)

    async def execute(self, run: IntegrationRun) -> None:
        inputs = CancelWorkflowRunInputs.from_execution_properties(
            run.execution_properties
        )
        rest_client = await self._get_rest_client(run)
        run_path = f"workflow run {inputs.run_id} in {inputs.org}/{inputs.repo}"

        await ocean.port_client.post_run_log(
            run,
            f"Cancelling {run_path}",
            status_label=CANCELLING_STATUS_LABEL,
            should_raise=False,
        )

        try:
            await rest_client.make_request(
                f"{rest_client.base_url}/repos/{inputs.org}/{inputs.repo}/actions/runs/{inputs.run_id}/cancel",
                method="POST",
                ignore_default_errors=False,
            )
        except httpx.HTTPStatusError as e:
            raise CancelWorkflowRunError.from_response(
                e.response,
                f"Could not cancel {run_path}",
                (
                    NOT_CANCELLABLE_STATUS_LABEL
                    if e.response.status_code == httpx.codes.CONFLICT
                    else None
                ),
            )

        logger.info(f"Requested cancellation of {run_path}", run_id=inputs.run_id)
        await ocean.port_client.report_run_completed(
            run,
            success=True,
            message=f"Cancellation requested for {run_path}",
            status_label=CANCEL_REQUESTED_STATUS_LABEL,
        )
