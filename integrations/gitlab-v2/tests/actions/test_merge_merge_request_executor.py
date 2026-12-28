from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from port_ocean.core.models import (
    WorkflowIntegrationActionConfig,
    WorkflowNodeRun,
    WorkflowNodeRunStatus,
)

from gitlab.actions.merge_merge_request_executor import MergeMergeRequestExecutor
from gitlab.helpers.exceptions import (
    GitlabMergeMergeRequestError,
    MissingExecutionPropertyError,
)

MR_RESPONSE = {
    "iid": 18,
    "state": "merged",
    "web_url": "https://gitlab.com/my-group/my-project/-/merge_requests/18",
    "merge_commit_sha": "abc123",
    "squash_commit_sha": None,
}


def make_run(execution_properties: dict[str, Any]) -> WorkflowNodeRun:
    return WorkflowNodeRun(
        id="run-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="test-installation-id",
            integrationProvider="gitlab",
            integrationInvocationType="merge_merge_request",
            integrationActionExecutionProperties=execution_properties,
        ),
    )


def http_error(status_code: int, body: dict[str, Any]) -> httpx.HTTPStatusError:
    response = MagicMock()
    response.status_code = status_code
    response.json.return_value = body
    return httpx.HTTPStatusError(
        str(status_code), request=MagicMock(), response=response
    )


@pytest.fixture
def executor() -> MergeMergeRequestExecutor:
    with patch("gitlab.actions.abstract_gitlab_executor.create_gitlab_client"):
        ex = MergeMergeRequestExecutor()
        ex.client = MagicMock()
        ex.client.merge_merge_request = AsyncMock(return_value=MR_RESPONSE)
        return ex


@pytest.fixture
def mock_port_client() -> MagicMock:
    client = MagicMock()
    client.update_run_started = AsyncMock()
    client.report_run_completed = AsyncMock()
    client.post_run_log = AsyncMock()
    return client


@pytest.fixture(autouse=True)
def no_user_token() -> Any:
    with patch(
        "gitlab.actions.abstract_gitlab_executor.resolve_user_token",
        AsyncMock(return_value=None),
    ):
        yield


@pytest.mark.asyncio
class TestMergeMergeRequestExecutor:
    async def test_happy_path_with_all_options(
        self, executor: MergeMergeRequestExecutor, mock_port_client: MagicMock
    ) -> None:
        run = make_run(
            {
                "projectId": "my-group/my-project",
                "mergeRequestIid": 18,
                "mergeCommitMessage": "Merge it",
                "squash": True,
                "squashCommitMessage": "Squashed",
                "shouldRemoveSourceBranch": "true",
                "sha": "deadbeef",
            }
        )
        with patch("gitlab.actions.merge_merge_request_executor.ocean") as mock_ocean:
            mock_ocean.port_client = mock_port_client
            await executor.execute(run)

        executor.client.merge_merge_request.assert_called_once_with(  # type: ignore[attr-defined]
            "my-group/my-project",
            "18",
            {
                "merge_commit_message": "Merge it",
                "squash": True,
                "squash_commit_message": "Squashed",
                "should_remove_source_branch": True,
                "sha": "deadbeef",
            },
        )
        mock_port_client.report_run_completed.assert_called_once_with(
            run,
            success=True,
            message=f"Merged merge request: {MR_RESPONSE['web_url']}",
            status_label="MR merged",
        )
        assert run.output == {
            "mergeRequestIid": "18",
            "mergeRequestUrl": MR_RESPONSE["web_url"],
            "mergeCommitSha": "abc123",
        }
        mock_port_client.update_run_started.assert_not_called()

    async def test_minimal_inputs_send_empty_payload(
        self, executor: MergeMergeRequestExecutor, mock_port_client: MagicMock
    ) -> None:
        run = make_run(
            {
                "projectId": "my-group/my-project",
                "mergeRequestIid": "18",
                "mergeCommitMessage": "  ",
                "sha": "",
            }
        )
        with patch("gitlab.actions.merge_merge_request_executor.ocean") as mock_ocean:
            mock_ocean.port_client = mock_port_client
            await executor.execute(run)

        executor.client.merge_merge_request.assert_called_once_with(  # type: ignore[attr-defined]
            "my-group/my-project", "18", {}
        )

    async def test_false_booleans_are_sent(
        self, executor: MergeMergeRequestExecutor, mock_port_client: MagicMock
    ) -> None:
        run = make_run(
            {
                "projectId": "my-group/my-project",
                "mergeRequestIid": "18",
                "squash": False,
                "shouldRemoveSourceBranch": False,
            }
        )
        with patch("gitlab.actions.merge_merge_request_executor.ocean") as mock_ocean:
            mock_ocean.port_client = mock_port_client
            await executor.execute(run)

        executor.client.merge_merge_request.assert_called_once_with(  # type: ignore[attr-defined]
            "my-group/my-project",
            "18",
            {"squash": False, "should_remove_source_branch": False},
        )

    async def test_squash_commit_sha_used_when_no_merge_commit(
        self, executor: MergeMergeRequestExecutor, mock_port_client: MagicMock
    ) -> None:
        executor.client.merge_merge_request = AsyncMock(  # type: ignore[method-assign]
            return_value={
                **MR_RESPONSE,
                "merge_commit_sha": None,
                "squash_commit_sha": "sq123",
            }
        )
        run = make_run({"projectId": "my-group/my-project", "mergeRequestIid": "18"})
        with patch("gitlab.actions.merge_merge_request_executor.ocean") as mock_ocean:
            mock_ocean.port_client = mock_port_client
            await executor.execute(run)

        assert run.output["mergeCommitSha"] == "sq123"

    async def test_missing_id_raises(self, executor: MergeMergeRequestExecutor) -> None:
        run = make_run({"mergeRequestIid": "18"})
        with pytest.raises(
            MissingExecutionPropertyError, match=r"projectId\s+field required"
        ) as exc_info:
            await executor.execute(run)

        assert exc_info.value.status_label == "Invalid inputs"
        executor.client.merge_merge_request.assert_not_called()  # type: ignore[attr-defined]

    async def test_missing_merge_request_iid_raises(
        self, executor: MergeMergeRequestExecutor
    ) -> None:
        run = make_run({"projectId": "my-group/my-project", "mergeRequestIid": " "})
        with pytest.raises(
            MissingExecutionPropertyError,
            match=r"mergeRequestIid\s+ensure this value has at least 1 characters",
        ):
            await executor.execute(run)

    async def test_invalid_boolean_raises(
        self, executor: MergeMergeRequestExecutor
    ) -> None:
        run = make_run(
            {
                "projectId": "my-group/my-project",
                "mergeRequestIid": "18",
                "squash": "maybe",
            }
        )
        with pytest.raises(MissingExecutionPropertyError, match="squash"):
            await executor.execute(run)

    @pytest.mark.parametrize(
        "status_code,message",
        [
            (405, "405 Method Not Allowed"),
            (409, "SHA does not match HEAD of source branch"),
            (422, "Branch cannot be merged"),
        ],
    )
    async def test_api_error_raises(
        self,
        executor: MergeMergeRequestExecutor,
        status_code: int,
        message: str,
    ) -> None:
        executor.client.merge_merge_request = AsyncMock(  # type: ignore[method-assign]
            side_effect=http_error(status_code, {"message": message})
        )
        run = make_run({"projectId": "my-group/my-project", "mergeRequestIid": "18"})
        with patch("gitlab.actions.merge_merge_request_executor.ocean") as mock_ocean:
            mock_ocean.port_client = MagicMock()
            mock_ocean.port_client.post_run_log = AsyncMock()
            with pytest.raises(GitlabMergeMergeRequestError, match=message) as exc_info:
                await executor.execute(run)

        assert "Could not merge merge request !18" in str(exc_info.value)
        assert exc_info.value.status_label == "Merge failed"

    @pytest.mark.parametrize(
        "response",
        [
            None,
            {},
            {"iid": 18, "web_url": MR_RESPONSE["web_url"]},
            {**MR_RESPONSE, "iid": "not-a-number"},
        ],
    )
    async def test_incomplete_response_raises(
        self, executor: MergeMergeRequestExecutor, response: Any
    ) -> None:
        executor.client.merge_merge_request = AsyncMock(  # type: ignore[method-assign]
            return_value=response,
        )
        run = make_run({"projectId": "my-group/my-project", "mergeRequestIid": "18"})
        with (
            patch("gitlab.actions.merge_merge_request_executor.ocean") as mock_ocean,
            pytest.raises(GitlabMergeMergeRequestError, match="unexpected response"),
        ):
            mock_ocean.port_client = MagicMock()
            mock_ocean.port_client.post_run_log = AsyncMock()
            await executor.execute(run)

    async def test_not_merged_state_raises(
        self, executor: MergeMergeRequestExecutor
    ) -> None:
        executor.client.merge_merge_request = AsyncMock(  # type: ignore[method-assign]
            return_value={**MR_RESPONSE, "state": "opened"},
        )
        run = make_run({"projectId": "my-group/my-project", "mergeRequestIid": "18"})
        with patch("gitlab.actions.merge_merge_request_executor.ocean") as mock_ocean:
            mock_ocean.port_client = MagicMock()
            mock_ocean.port_client.post_run_log = AsyncMock()
            mock_ocean.port_client.report_run_completed = AsyncMock()
            with pytest.raises(
                GitlabMergeMergeRequestError,
                match=r"state\s+unexpected value; permitted: 'merged'",
            ):
                await executor.execute(run)

            mock_ocean.port_client.report_run_completed.assert_not_called()

    async def test_partition_key(self, executor: MergeMergeRequestExecutor) -> None:
        run = make_run({"projectId": "my-group/my-project", "mergeRequestIid": "18"})
        assert await executor._get_partition_key(run) == "my-group/my-project/18"

    async def test_partition_key_missing_inputs_returns_none(
        self, executor: MergeMergeRequestExecutor
    ) -> None:
        assert await executor._get_partition_key(make_run({})) is None
        assert (
            await executor._get_partition_key(
                make_run({"projectId": "my-group/my-project"})
            )
            is None
        )
