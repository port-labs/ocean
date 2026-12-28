import asyncio
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from port_ocean.core.models import (
    ActionRun,
    ActionRunStatus,
    IntegrationActionInvocationPayload,
    WorkflowIntegrationActionConfig,
    WorkflowNodeRun,
    WorkflowNodeRunStatus,
)
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

from actions.abstract_executor import CopilotActionError
from actions.trigger_agent_executor import TriggerAgentExecutor
from clients.models import AgentTask
from integration import GithubCopilotIntegration

ROOT = Path(__file__).parent.parent
REQUEST = httpx.Request("POST", "https://api.github.com/agents")
TASKS_URL = "https://github.com/my-org/my-repo/tasks"
LINK = f"{TASKS_URL}/t1"
PR_URL = "https://github.com/my-org/my-repo/pull/7"
START_OUTPUT = {
    "taskId": "t1",
    "url": LINK,
    "repository": "my-org/my-repo",
    "state": "queued",
}


def _new_task() -> AgentTask:
    return AgentTask(id="t1", state="queued", html_url=LINK)


def _finished_task(state: str = "completed", pull: bool = True) -> AgentTask:
    artifacts: list[dict[str, Any]] = [
        {
            "type": "branch",
            "data": {
                "head_ref": "refs/heads/copilot/fix",
                "base_ref": "refs/heads/main",
            },
        }
    ]
    if pull:
        artifacts.append({"type": "pull", "data": {"id": 5}})
    return AgentTask.model_validate(
        {
            "id": "t1",
            "state": state,
            "html_url": LINK,
            "artifacts": artifacts,
            "sessions": [
                {"id": "s2", "model": "late", "created_at": "2026-12-02T20:00:00Z"},
                {"id": "s1", "model": "first", "created_at": "2026-12-02T19:00:00Z"},
            ],
        }
    )


def _inputs(**overrides: Any) -> dict[str, Any]:
    return {"repository": "my-repo", "prompt": "Fix it", **overrides}


def _action_run(**overrides: Any) -> ActionRun:
    return ActionRun(
        id="run-1",
        status=ActionRunStatus.IN_PROGRESS,
        action=ActionRun.Action(identifier="trigger_agent"),
        payload=IntegrationActionInvocationPayload(
            type="INTEGRATION_ACTION",
            installationId="installation",
            integrationActionType="trigger_agent",
            integrationActionExecutionProperties=_inputs(**overrides),
        ),
    )


def _workflow_run(**overrides: Any) -> WorkflowNodeRun:
    return WorkflowNodeRun(
        id="run-1",
        status=WorkflowNodeRunStatus.IN_PROGRESS,
        config=WorkflowIntegrationActionConfig(
            type="INTEGRATION_ACTION",
            installationId="installation",
            integrationProvider="github-copilot",
            integrationInvocationType="trigger_agent",
            integrationActionExecutionProperties=_inputs(**overrides),
        ),
    )


def _status_error(status: int, **kwargs: Any) -> httpx.HTTPStatusError:
    response = httpx.Response(status, request=REQUEST, **kwargs)
    return httpx.HTTPStatusError("failed", request=REQUEST, response=response)


@pytest.fixture
def mock_ocean() -> Iterator[MagicMock]:
    mock = MagicMock()
    mock.port_client.post_run_log = AsyncMock()

    async def update_run_started(
        run: Any, link: str, external_id: str, extra_output: Any, status_label: str
    ) -> None:
        # As the real client does.
        if isinstance(run, WorkflowNodeRun):
            run.output = dict(extra_output)

    mock.port_client.update_run_started = AsyncMock(side_effect=update_run_started)
    mock.port_client.report_run_completed = AsyncMock()
    mock.register_raw = AsyncMock()
    with (
        patch("actions.trigger_agent_executor.ocean", mock),
        patch("actions.task_wait.ocean", mock),
        patch("actions.abstract_executor.ocean", mock),
    ):
        yield mock


@pytest.fixture
def client() -> MagicMock:
    client = MagicMock()
    client.organization = "my-org"
    client.web_url = "https://github.com"
    client.create_agent_task = AsyncMock(return_value=_new_task())
    client.get_agent_task = AsyncMock(return_value=_finished_task())
    client.enrich_agent_task = AsyncMock(return_value={"id": "t1"})
    client.enrich_agent_sessions = AsyncMock(return_value=[{"id": "s1"}])
    client.find_pull_request_url = AsyncMock(return_value=PR_URL)
    return client


@pytest.fixture
def executor(client: MagicMock) -> TriggerAgentExecutor:
    executor = TriggerAgentExecutor()
    executor.client = client
    return executor


def _reported(mock_ocean: MagicMock) -> tuple[bool, str, str]:
    report = mock_ocean.port_client.report_run_completed
    report.assert_awaited_once()
    _, success, message = report.await_args.args
    return success, report.await_args.kwargs["status_label"], message


async def test_start_without_waiting(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    run = _workflow_run()

    await executor.execute(run)

    mock_ocean.port_client.update_run_started.assert_awaited_once_with(
        run,
        LINK,
        "github_copilot:t1",
        extra_output=START_OUTPUT,
        status_label="Task started",
    )
    assert _reported(mock_ocean) == (
        True,
        "Task started",
        f"Copilot started the task.\nTask: {LINK}",
    )
    assert run.output == START_OUTPUT
    client.create_agent_task.assert_awaited_once_with(
        "my-org", "my-repo", {"prompt": "Fix it", "create_pull_request": False}
    )
    client.get_agent_task.assert_not_awaited()
    client.enrich_agent_task.assert_awaited_once_with(_new_task(), "my-org", "my-repo")
    mock_ocean.register_raw.assert_awaited_once_with(
        "copilot-agent-task", [{"id": "t1"}]
    )


async def test_the_given_owner_is_used(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    client.organization = None

    await executor.execute(_action_run(repository="other/repo"))

    assert client.create_agent_task.await_args.args[:2] == ("other", "repo")
    assert client.enrich_agent_task.await_args.args[1:] == ("other", "repo")


async def test_link_is_built_when_github_gives_none(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    client.create_agent_task.return_value = AgentTask(id="t1")

    await executor.execute(_action_run())

    assert mock_ocean.port_client.update_run_started.await_args.args[1] == LINK


async def test_link_is_logged_first_after_the_post(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    calls = MagicMock()
    calls.attach_mock(client.create_agent_task, "post")
    calls.attach_mock(mock_ocean.port_client.post_run_log, "log")
    calls.attach_mock(mock_ocean.port_client.update_run_started, "started")
    calls.attach_mock(client.enrich_agent_task, "enrich")

    await executor.execute(_action_run())

    names = [name for name, _, _ in calls.mock_calls]
    assert names[:5] == ["log", "post", "log", "started", "enrich"]
    assert LINK in calls.mock_calls[2].args[1]


@pytest.mark.parametrize("pull", [True, False])
async def test_completed_task(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    mock_ocean: MagicMock,
    pull: bool,
) -> None:
    client.get_agent_task.return_value = _finished_task(pull=pull)
    run = _workflow_run(reportCompletion=True)

    await executor.execute(run)

    expected = {
        **START_OUTPUT,
        "state": "completed",
        "sessionId": "s1",
        "model": "first",
        "headBranch": "copilot/fix",
        "baseBranch": "main",
    }
    success, label, message = _reported(mock_ocean)
    assert (success, label) == (True, "Task completed")
    client.get_agent_task.assert_awaited_once_with(
        "my-org", "my-repo", "t1", skip_retry=True
    )
    if pull:
        expected["pullRequestUrl"] = PR_URL
        assert f"Pull request: {PR_URL}" in message
        client.find_pull_request_url.assert_awaited_once_with(
            "my-org", "my-repo", "copilot/fix", 5
        )
    else:
        assert "Any changes are on branch copilot/fix" in message
        client.find_pull_request_url.assert_not_awaited()
    assert run.output == expected
    kinds = [c.args[0] for c in mock_ocean.register_raw.await_args_list]
    assert kinds == [
        "copilot-agent-task",
        "copilot-agent-task",
        "copilot-agent-session",
    ]
    client.enrich_agent_sessions.assert_awaited_once_with(
        _finished_task(pull=pull).sessions, {"id": "t1"}
    )


async def test_state_changes_are_logged(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    client.get_agent_task.side_effect = [_new_task(), _finished_task()]

    with patch("actions.task_wait.asyncio.sleep", AsyncMock()):
        await executor.execute(_action_run(reportCompletion=True))

    labels = [
        c.kwargs.get("status_label")
        for c in mock_ocean.port_client.post_run_log.await_args_list
    ]
    assert "Agent running" in labels


async def test_failed_task(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    client.get_agent_task.return_value = _finished_task("failed", pull=False)
    run = _workflow_run(reportCompletion=True)

    await executor.execute(run)

    success, label, message = _reported(mock_ocean)
    assert (success, label) == (False, "Task failed")
    assert LINK in message
    assert run.output["state"] == "failed"


async def test_unexpected_error_while_waiting_names_the_task(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    client.get_agent_task.side_effect = RuntimeError("bug")

    with pytest.raises(CopilotActionError) as raised:
        await executor.execute(_action_run(reportCompletion=True))

    assert raised.value.status_label == "Tracking failed"
    assert LINK in str(raised.value)


@pytest.mark.parametrize(
    "error",
    [
        _status_error(403, json={"message": "Resource not accessible"}),
        _status_error(422, json={"message": "Validation Failed"}),
        _status_error(429),
    ],
)
async def test_rejected_start(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    mock_ocean: MagicMock,
    error: httpx.HTTPStatusError,
) -> None:
    client.create_agent_task.side_effect = error

    with pytest.raises(CopilotActionError) as raised:
        await executor.execute(_action_run())

    assert raised.value.status_label == "Start failed"
    assert "may have started" not in str(raised.value)
    client.create_agent_task.assert_awaited_once()


@pytest.mark.parametrize(
    "outcome",
    [
        _status_error(502),
        httpx.ReadTimeout("slow"),
        httpx.RemoteProtocolError("closed"),
        json.JSONDecodeError("bad", "", 0),
    ],
)
async def test_unconfirmed_start(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    mock_ocean: MagicMock,
    outcome: Any,
) -> None:
    client.create_agent_task.side_effect = [outcome]

    with pytest.raises(CopilotActionError) as raised:
        await executor.execute(_action_run())

    assert raised.value.status_label == "Start failed"
    assert "may have started" in str(raised.value)
    assert TASKS_URL in str(raised.value)
    client.create_agent_task.assert_awaited_once()


@pytest.mark.parametrize(
    "error",
    [httpx.ConnectError("x"), httpx.ConnectTimeout("x"), httpx.PoolTimeout("x")],
)
async def test_unsent_start(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    mock_ocean: MagicMock,
    error: Exception,
) -> None:
    client.create_agent_task.side_effect = error

    with pytest.raises(CopilotActionError) as raised:
        await executor.execute(_action_run())

    assert raised.value.status_label == "Start failed"
    assert "may have started" not in str(raised.value)


async def test_missing_owner(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    client.organization = None

    with pytest.raises(InvalidActionParametersError, match="owner/repo"):
        await executor.execute(_action_run())

    client.create_agent_task.assert_not_awaited()


@pytest.mark.parametrize("failing", ["update_run_started", "report_run_completed"])
async def test_port_errors_after_the_start_name_the_task(
    executor: TriggerAgentExecutor, mock_ocean: MagicMock, failing: str
) -> None:
    getattr(mock_ocean.port_client, failing).side_effect = httpx.ConnectError("down")

    with pytest.raises(CopilotActionError, match="The task started") as raised:
        await executor.execute(_action_run())

    assert LINK in str(raised.value)


async def test_failed_upsert_does_not_fail_the_run(
    executor: TriggerAgentExecutor, mock_ocean: MagicMock
) -> None:
    mock_ocean.register_raw.side_effect = RuntimeError("down")

    await executor.execute(_action_run())

    assert _reported(mock_ocean)[0]


async def test_slow_upsert_is_only_a_warning(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    async def hang(*_: Any) -> None:
        await asyncio.Event().wait()

    client.enrich_agent_task.side_effect = hang

    with patch("actions.abstract_executor.CATALOG_TIMEOUT_SECONDS", 0.01):
        await executor.execute(_action_run())

    assert _reported(mock_ocean)[0]
    warning = mock_ocean.port_client.post_run_log.await_args
    assert warning.kwargs["level"] == "WARNING"
    assert "TimeoutError" in warning.args[1]


def test_metadata_matches_the_spec() -> None:
    spec = json.loads((ROOT / ".port" / "spec.json").read_text())
    (action,) = spec["actions"]

    assert TriggerAgentExecutor.ACTION_NAME == action["name"]
    assert TriggerAgentExecutor.ACTION_ICON == action["icon"]
    assert TriggerAgentExecutor.ACTION_DESCRIPTION == action["description"]
    assert GithubCopilotIntegration.action_executors == [TriggerAgentExecutor]
