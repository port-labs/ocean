import json
from collections.abc import Generator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from github.actions.create_repository_executor import CreateRepositoryExecutor
from github.actions.exceptions import CreateRepositoryError
from github.clients.http.rest_client import GithubRestClient
from port_ocean.exceptions.execution_manager import InvalidActionParametersError
from port_ocean.core.models import (
    ActionRun,
    IntegrationActionInvocationPayload,
    RunStatus,
    WorkflowIntegrationActionConfig,
    WorkflowNodeRun,
    WorkflowNodeRunStatus,
)

ACTION = "create_repository"
SPEC_PATH = Path(__file__).parents[3] / ".port" / "spec.json"

REPOSITORY_RESPONSE = {
    "id": 1296269,
    "name": "new-repo",
    "full_name": "port-labs/new-repo",
    "html_url": "https://github.com/port-labs/new-repo",
    "private": True,
    "visibility": "private",
}

REQUIRED_PROPS = {"org": "port-labs", "name": "new-repo"}


def make_run(execution_properties: dict[str, Any]) -> ActionRun:
    return ActionRun(
        id="run-123",
        status=RunStatus.IN_PROGRESS,
        action=ActionRun.Action(identifier=ACTION),
        payload=IntegrationActionInvocationPayload(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationActionType=ACTION,
            integrationActionExecutionProperties=execution_properties,
        ),
    )


def make_workflow_run(execution_properties: dict[str, Any]) -> WorkflowNodeRun:
    return WorkflowNodeRun(
        id="run-456",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="inst-1",
            integrationProvider="github-ocean",
            integrationInvocationType=ACTION,
            integrationActionExecutionProperties=execution_properties,
        ),
    )


def make_http_error(status: int, message: str) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://api.github.com/orgs/port-labs/repos")
    response = httpx.Response(status, json={"message": message}, request=request)
    return httpx.HTTPStatusError(str(status), request=request, response=response)


@pytest.fixture
def mock_rest_client() -> MagicMock:
    client = MagicMock(spec=GithubRestClient)
    client.base_url = "https://ghe.example.com/api/v3"
    client.send_api_request = AsyncMock(return_value=dict(REPOSITORY_RESPONSE))
    client.get_rate_limit_status = MagicMock(return_value=None)
    return client


@pytest.fixture
def mock_port_client() -> MagicMock:
    port_client = MagicMock()
    port_client.post_run_log = AsyncMock()
    port_client.report_run_completed = AsyncMock()
    return port_client


@pytest.fixture
def executor(
    mock_rest_client: MagicMock,
) -> Generator[CreateRepositoryExecutor, None, None]:
    with patch(
        "github.actions.abstract_github_executor.create_github_client_for_org",
        new=AsyncMock(return_value=mock_rest_client),
    ):
        yield CreateRepositoryExecutor()


async def run_executor(
    executor: CreateRepositoryExecutor,
    run: ActionRun | WorkflowNodeRun,
    mock_port_client: MagicMock,
) -> None:
    with patch("github.actions.create_repository_executor.ocean") as mock_ocean:
        mock_ocean.port_client = mock_port_client
        await executor.execute(run)


class TestCreateRepositoryExecutor:
    @pytest.mark.asyncio
    async def test_happy_path_defaults_to_private(
        self,
        executor: CreateRepositoryExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run(dict(REQUIRED_PROPS))

        await run_executor(executor, run, mock_port_client)

        mock_rest_client.send_api_request.assert_awaited_once()
        call = mock_rest_client.send_api_request.call_args
        assert call.args[0] == "https://ghe.example.com/api/v3/orgs/port-labs/repos"
        assert call.kwargs["method"] == "POST"
        assert call.kwargs["ignore_default_errors"] is False
        assert call.kwargs["json_data"] == {"name": "new-repo", "visibility": "private"}

        mock_port_client.post_run_log.assert_awaited_once()
        assert mock_port_client.post_run_log.call_args.kwargs["should_raise"] is False
        mock_port_client.report_run_completed.assert_awaited_once_with(
            run,
            success=True,
            message="Repository port-labs/new-repo created: https://github.com/port-labs/new-repo",
            status_label="Repository created",
        )

    @pytest.mark.asyncio
    async def test_all_optionals_mapped(
        self,
        executor: CreateRepositoryExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        mock_rest_client.send_api_request.return_value = {
            **REPOSITORY_RESPONSE,
            "private": False,
            "visibility": "public",
            "description": "A test repository",
        }
        run = make_run(
            {
                **REQUIRED_PROPS,
                "visibility": "public",
                "description": "A test repository",
                "autoInit": True,
            }
        )

        await run_executor(executor, run, mock_port_client)

        payload = mock_rest_client.send_api_request.call_args.kwargs["json_data"]
        assert payload == {
            "name": "new-repo",
            "visibility": "public",
            "description": "A test repository",
            "auto_init": True,
        }
        assert "private" not in payload
        assert "autoInit" not in payload

    @pytest.mark.asyncio
    async def test_auto_init_false_is_sent(
        self,
        executor: CreateRepositoryExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run({**REQUIRED_PROPS, "autoInit": False})

        await run_executor(executor, run, mock_port_client)

        payload = mock_rest_client.send_api_request.call_args.kwargs["json_data"]
        assert payload["auto_init"] is False

    @pytest.mark.asyncio
    @pytest.mark.parametrize("blank", [None, ""])
    async def test_blank_optionals_dropped_and_visibility_stays_private(
        self,
        blank: str | None,
        executor: CreateRepositoryExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run(
            {
                **REQUIRED_PROPS,
                "visibility": blank,
                "description": blank,
                "autoInit": None,
            }
        )

        await run_executor(executor, run, mock_port_client)

        payload = mock_rest_client.send_api_request.call_args.kwargs["json_data"]
        assert payload == {"name": "new-repo", "visibility": "private"}

    @pytest.mark.asyncio
    async def test_whitespace_description_dropped(
        self,
        executor: CreateRepositoryExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run({**REQUIRED_PROPS, "description": "   "})

        await run_executor(executor, run, mock_port_client)

        payload = mock_rest_client.send_api_request.call_args.kwargs["json_data"]
        assert "description" not in payload

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "description",
        ["First line\nSecond line", "tab\tseparated", "trailing newline\n"],
    )
    async def test_description_with_control_characters_rejected_before_request(
        self,
        description: str,
        executor: CreateRepositoryExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run({**REQUIRED_PROPS, "description": description})

        with pytest.raises(
            InvalidActionParametersError,
            match="description: .*must not contain control characters",
        ):
            await run_executor(executor, run, mock_port_client)

        mock_rest_client.send_api_request.assert_not_awaited()
        mock_port_client.report_run_completed.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_description_not_stored_raises(
        self,
        executor: CreateRepositoryExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        mock_rest_client.send_api_request.return_value = {
            **REPOSITORY_RESPONSE,
            "description": None,
        }
        run = make_run({**REQUIRED_PROPS, "description": "A test repository"})

        with pytest.raises(
            CreateRepositoryError, match="did not store the description"
        ):
            await run_executor(executor, run, mock_port_client)

        mock_port_client.report_run_completed.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_validation_error_message_reported(
        self,
        executor: CreateRepositoryExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        request = httpx.Request("POST", "https://api.github.com/orgs/port-labs/repos")
        response = httpx.Response(
            422,
            json={
                "message": "Repository creation failed.",
                "errors": [
                    {
                        "resource": "Repository",
                        "code": "custom",
                        "field": "description",
                        "message": "description control characters are not allowed",
                    },
                    {"resource": "Repository", "code": "invalid", "field": "name"},
                ],
            },
            request=request,
        )
        mock_rest_client.send_api_request.side_effect = httpx.HTTPStatusError(
            "422", request=request, response=response
        )

        with pytest.raises(CreateRepositoryError) as exc_info:
            await run_executor(
                executor, make_run(dict(REQUIRED_PROPS)), mock_port_client
            )

        assert str(exc_info.value) == (
            "Could not create repository 'new-repo' in port-labs: "
            "Repository creation failed."
        )

    @pytest.mark.asyncio
    async def test_invalid_visibility_rejected_before_request(
        self,
        executor: CreateRepositoryExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run({**REQUIRED_PROPS, "visibility": "internal"})

        with pytest.raises(InvalidActionParametersError, match="visibility"):
            await run_executor(executor, run, mock_port_client)

        mock_rest_client.send_api_request.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_sets_workflow_output(
        self,
        executor: CreateRepositoryExecutor,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_workflow_run(dict(REQUIRED_PROPS))

        await run_executor(executor, run, mock_port_client)

        assert run.output == {
            "repositoryId": "1296269",
            "repositoryFullName": "port-labs/new-repo",
            "repositoryUrl": "https://github.com/port-labs/new-repo",
        }

    @pytest.mark.asyncio
    @pytest.mark.parametrize("missing", ["org", "name"])
    async def test_missing_required_input(
        self,
        missing: str,
        executor: CreateRepositoryExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        props = dict(REQUIRED_PROPS)
        del props[missing]

        with pytest.raises(InvalidActionParametersError, match=missing):
            await run_executor(executor, make_run(props), mock_port_client)

        mock_rest_client.send_api_request.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("empty", ["org", "name"])
    async def test_empty_required_input(
        self,
        empty: str,
        executor: CreateRepositoryExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        props = {**REQUIRED_PROPS, empty: ""}

        with pytest.raises(InvalidActionParametersError, match=empty):
            await run_executor(executor, make_run(props), mock_port_client)

        mock_rest_client.send_api_request.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("status", "message"),
        [
            (403, "Resource not accessible by integration"),
            (404, "Not Found"),
            (422, "Repository creation failed: name already exists on this account"),
        ],
    )
    async def test_http_error_raises(
        self,
        status: int,
        message: str,
        executor: CreateRepositoryExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        mock_rest_client.send_api_request.side_effect = make_http_error(status, message)

        with pytest.raises(CreateRepositoryError) as exc_info:
            await run_executor(
                executor, make_run(dict(REQUIRED_PROPS)), mock_port_client
            )

        assert str(exc_info.value) == (
            f"Could not create repository 'new-repo' in port-labs: {message}"
        )
        mock_port_client.report_run_completed.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "response",
        [
            {},
            {k: v for k, v in REPOSITORY_RESPONSE.items() if k != "id"},
            {k: v for k, v in REPOSITORY_RESPONSE.items() if k != "full_name"},
            {k: v for k, v in REPOSITORY_RESPONSE.items() if k != "html_url"},
            {**REPOSITORY_RESPONSE, "name": ""},
        ],
    )
    async def test_incomplete_response(
        self,
        response: dict[str, Any],
        executor: CreateRepositoryExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        mock_rest_client.send_api_request.return_value = response

        with pytest.raises(CreateRepositoryError, match="incomplete response"):
            await run_executor(
                executor, make_run(dict(REQUIRED_PROPS)), mock_port_client
            )

        mock_port_client.report_run_completed.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("returned", ["public", None])
    async def test_visibility_mismatch_raises(
        self,
        returned: str | None,
        executor: CreateRepositoryExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        mock_rest_client.send_api_request.return_value = {
            **REPOSITORY_RESPONSE,
            "visibility": returned,
        }

        with pytest.raises(CreateRepositoryError, match="instead of 'private'"):
            await run_executor(
                executor, make_run(dict(REQUIRED_PROPS)), mock_port_client
            )

        mock_port_client.report_run_completed.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_renamed_repository_reported(
        self,
        executor: CreateRepositoryExecutor,
        mock_rest_client: MagicMock,
        mock_port_client: MagicMock,
    ) -> None:
        run = make_run({"org": "port-labs", "name": "new repo"})

        await run_executor(executor, run, mock_port_client)

        message = mock_port_client.report_run_completed.call_args.kwargs["message"]
        assert message.endswith("(GitHub renamed 'new repo' to 'new-repo')")

    @pytest.mark.asyncio
    async def test_partition_key_is_none(
        self, executor: CreateRepositoryExecutor
    ) -> None:
        run = make_run(dict(REQUIRED_PROPS))
        assert await executor._get_partition_key(run) is None

    def test_action_name(self, executor: CreateRepositoryExecutor) -> None:
        assert executor.ACTION_NAME == ACTION

    def test_spec_matches_executor_inputs(self) -> None:
        spec = json.loads(SPEC_PATH.read_text())
        assert spec["actionsProcessingEnabled"] is True
        action = next(a for a in spec["actions"] if a["name"] == ACTION)
        inputs = {i["name"]: i for i in action["inputs"]}
        assert list(inputs) == ["org", "name", "visibility", "description", "autoInit"]
        assert inputs["org"]["required"] is True
        assert inputs["name"]["required"] is True
        assert inputs["visibility"]["enum"] == ["public", "private"]
        assert inputs["visibility"]["default"] == "private"
        assert inputs["autoInit"]["type"] == "boolean"
        assert inputs["autoInit"]["default"] is False
