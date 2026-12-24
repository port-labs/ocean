import asyncio
import json
from collections.abc import Iterator
from itertools import count
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from port_ocean.core.models import (
    ActionRun,
    ActionRunStatus,
    IntegrationActionInvocationPayload,
    IntegrationRun,
    WorkflowIntegrationActionConfig,
    WorkflowNodeRun,
    WorkflowNodeRunStatus,
)
from port_ocean.exceptions.execution_manager import InvalidActionParametersError

from actions.exceptions import CopilotActionError
from actions.trigger_agent_executor import TriggerAgentExecutor
from integration import GithubCopilotIntegration

ROOT = Path(__file__).parent.parent
REQUEST = httpx.Request("POST", "https://api.github.com/agents")
ORGANIZATION = {"login": "my-org"}
REPOSITORY = {"name": "my-repo", "html_url": "https://github.com/my-org/my-repo"}
TASKS_URL = "https://github.com/my-org/my-repo/tasks"
LINK = f"{TASKS_URL}/t1"
PR_URL = "https://github.com/my-org/my-repo/pull/7"
START_OUTPUT = {
    "taskId": "t1",
    "url": LINK,
    "repository": "my-org/my-repo",
    "state": "queued",
}


def _new_task() -> dict[str, Any]:
    return {"id": "t1", "state": "queued", "html_url": LINK}


def _finished_task(state: str = "completed", pull: bool = True) -> dict[str, Any]:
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
    return {
        "id": "t1",
        "state": state,
        "html_url": LINK,
        "artifacts": artifacts,
        "sessions": [
            {"id": "s2", "model": "late", "created_at": "2026-12-02T20:00:00Z"},
            {
                "id": "s1",
                "model": "first",
                "created_at": "2026-12-02T19:00:00Z",
            },
        ],
    }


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
    mock.port_client.update_run_started = AsyncMock()
    mock.port_client.report_run_completed = AsyncMock()
    mock.integration.port_app_config_handler.get_port_app_config = AsyncMock()
    mock.register_raw = AsyncMock()
    with (
        patch("actions.trigger_agent_executor.ocean", mock),
        patch("actions.abstract_executor.ocean", mock),
    ):
        yield mock


@pytest.fixture
def client() -> MagicMock:
    client = MagicMock()
    client.get_organization = AsyncMock(return_value=ORGANIZATION)
    client.get_repository = AsyncMock(return_value=REPOSITORY)
    client.create_agent_task = AsyncMock(return_value=_new_task())
    client.get_agent_task = AsyncMock(return_value=_finished_task())
    client.enrich_agent_task = AsyncMock(side_effect=lambda task, *_: task)
    client.enrich_task_sessions = AsyncMock(
        side_effect=lambda task: task.get("sessions") or []
    )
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
    kwargs = report.await_args.kwargs
    return kwargs["success"], kwargs["status_label"], kwargs["message"]


async def test_start_without_waiting(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    run = _workflow_run()

    await executor.execute(run)

    mock_ocean.port_client.update_run_started.assert_awaited_once_with(
        run, LINK, "github_copilot:t1", extra_output=START_OUTPUT
    )
    assert _reported(mock_ocean) == (
        True,
        "Task started",
        f"Copilot started the task.\nTask: {LINK}",
    )
    assert run.output == START_OUTPUT
    client.create_agent_task.assert_awaited_once_with(
        ORGANIZATION,
        REPOSITORY,
        {"prompt": "Fix it", "create_pull_request": False},
    )
    client.get_agent_task.assert_not_awaited()
    mock_ocean.register_raw.assert_awaited_once()


async def test_link_is_built_when_github_gives_none(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    client.create_agent_task.return_value = {"id": "t1"}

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
    assert calls.mock_calls[2].kwargs["status_label"] == "Task started"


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
        ORGANIZATION, REPOSITORY, "t1", skip_retry=True
    )
    if pull:
        expected["pullRequestUrl"] = PR_URL
        assert f"Pull request: {PR_URL}" in message
        client.find_pull_request_url.assert_awaited_once_with(
            ORGANIZATION, REPOSITORY, "copilot/fix", 5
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
    assert "sessions" not in mock_ocean.register_raw.await_args_list[1].args[1][0]


async def test_failing_pull_request_lookup_means_no_link(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    client.find_pull_request_url.side_effect = KeyError("html_url")
    run = _workflow_run(reportCompletion=True)

    await executor.execute(run)

    assert _reported(mock_ocean)[0]
    assert "pullRequestUrl" not in run.output


async def test_state_changes_are_logged(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    client.get_agent_task.side_effect = [_new_task(), _finished_task()]

    with patch("actions.task_wait.asyncio.sleep", AsyncMock()):
        await executor.execute(_action_run(reportCompletion=True))

    labels = [
        c.kwargs["status_label"]
        for c in mock_ocean.port_client.post_run_log.await_args_list
    ]
    assert "Agent running" in labels


async def test_failed_task_raises(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    client.get_agent_task.return_value = _finished_task("failed", pull=False)
    run = _workflow_run(reportCompletion=True)

    with pytest.raises(CopilotActionError) as raised:
        await executor.execute(run)

    assert raised.value.status_label == "Task failed"
    assert LINK in str(raised.value)
    assert run.output["state"] == "failed"
    mock_ocean.port_client.report_run_completed.assert_not_awaited()


async def test_deadline(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    client.get_agent_task.return_value = _new_task()

    with (
        # Every reading is 10 seconds later. The event loop reads this clock too.
        patch("actions.task_wait.time.monotonic", side_effect=count(0.0, 10.0)),
        pytest.raises(CopilotActionError) as raised,
    ):
        await executor.execute(_action_run(reportCompletion=True, timeoutSeconds=1))

    assert raised.value.status_label == "Timed out"
    assert LINK in str(raised.value)


async def test_unexpected_error_while_waiting_names_the_task(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    client.get_agent_task.side_effect = RuntimeError("bug")

    with pytest.raises(CopilotActionError) as raised:
        await executor.execute(_action_run(reportCompletion=True))

    assert raised.value.status_label == "Wait failed"
    assert LINK in str(raised.value)


@pytest.mark.parametrize(
    "error",
    [
        _status_error(403, json={"message": "Resource not accessible"}),
        _status_error(422, json={"message": "Validation Failed"}),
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


@pytest.mark.parametrize("status", [403, 404])
async def test_rejected_start_hint(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    mock_ocean: MagicMock,
    status: int,
) -> None:
    client.create_agent_task.side_effect = _status_error(
        status, json={"message": "Rejected"}
    )

    with pytest.raises(CopilotActionError) as raised:
        await executor.execute(_action_run())

    assert "Agent tasks: Read and write" in str(raised.value)
    assert "repository name" not in str(raised.value)


@pytest.mark.parametrize("method", ["get_organization", "get_repository"])
async def test_forbidden_lookup_hint(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    mock_ocean: MagicMock,
    method: str,
) -> None:
    getattr(client, method).side_effect = _status_error(
        403, json={"message": "Resource protected by organization SAML enforcement"}
    )

    with pytest.raises(CopilotActionError) as raised:
        await executor.execute(_action_run())

    assert raised.value.status_label == "Lookup failed"
    assert "SSO authorization" in str(raised.value)
    assert "Agent tasks" not in str(raised.value)
    client.create_agent_task.assert_not_awaited()


@pytest.mark.parametrize(
    "outcome",
    [
        _status_error(502),
        httpx.ReadTimeout("slow"),
        httpx.RemoteProtocolError("closed"),
        json.JSONDecodeError("bad", "", 0),
        {"message": "accepted"},
        [],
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


async def test_rate_limited_start_is_retried(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    client.create_agent_task.side_effect = [
        _status_error(429, headers={"retry-after": "7"}),
        _new_task(),
    ]

    with patch("actions.abstract_executor.asyncio.sleep", AsyncMock()) as sleep:
        await executor.execute(_action_run())

    sleep.assert_awaited_once_with(7.0)
    assert client.create_agent_task.await_count == 2
    assert _reported(mock_ocean)[0]


async def test_unknown_repository(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    client.get_repository.return_value = None

    with pytest.raises(CopilotActionError) as raised:
        await executor.execute(_action_run())

    assert raised.value.status_label == "Unknown repository"
    assert "my-org/my-repo" in str(raised.value)
    client.create_agent_task.assert_not_awaited()


async def test_wrong_owner(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    with pytest.raises(InvalidActionParametersError):
        await executor.execute(_action_run(repository="other/my-repo"))

    client.create_agent_task.assert_not_awaited()


async def test_lookup_timeout(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    async def hang(*_: Any) -> None:
        await asyncio.Event().wait()

    client.get_repository.side_effect = hang

    with (
        patch("actions.trigger_agent_executor.LOOKUP_TIMEOUT_SECONDS", 0.01),
        pytest.raises(CopilotActionError) as raised,
    ):
        await executor.execute(_action_run())

    assert raised.value.status_label == "Lookup failed"
    assert "No task was started" in str(raised.value)
    client.create_agent_task.assert_not_awaited()


@pytest.mark.parametrize(
    "failing", ["update_run_started", "upsert", "enrich", "report", "log"]
)
@pytest.mark.parametrize("report_completion", [True, False])
async def test_failures_after_the_start_do_not_fail_the_run(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    mock_ocean: MagicMock,
    failing: str,
    report_completion: bool,
) -> None:
    mocks = {
        "update_run_started": mock_ocean.port_client.update_run_started,
        "upsert": mock_ocean.register_raw,
        "enrich": client.enrich_agent_task,
        "report": mock_ocean.port_client.report_run_completed,
        "log": mock_ocean.port_client.post_run_log,
    }
    mocks[failing].side_effect = RuntimeError("down")

    await executor.execute(_action_run(reportCompletion=report_completion))

    client.create_agent_task.assert_awaited_once()
    report = mock_ocean.port_client.report_run_completed
    assert report.await_args_list[0].kwargs["success"]


@pytest.mark.parametrize("second", [None, RuntimeError("still down")])
async def test_failed_report_is_retried_without_the_message(
    executor: TriggerAgentExecutor,
    mock_ocean: MagicMock,
    second: Exception | None,
) -> None:
    report = mock_ocean.port_client.report_run_completed
    report.side_effect = [httpx.ConnectError("down"), second]

    await executor.execute(_action_run())

    first_call, second_call = report.await_args_list
    assert first_call.kwargs["message"] is not None
    assert second_call.kwargs == {**first_call.kwargs, "message": None}


async def test_slow_upsert_is_only_a_warning(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    async def hang(*_: Any) -> None:
        await asyncio.Event().wait()

    client.enrich_agent_task.side_effect = hang

    with patch("actions.trigger_agent_executor.CATALOG_TIMEOUT_SECONDS", 0.01):
        await executor.execute(_action_run())

    assert _reported(mock_ocean)[0]
    warning = mock_ocean.port_client.post_run_log.await_args
    assert warning.kwargs["level"] == "WARNING"
    assert "TimeoutError" in warning.args[1]


async def test_output_is_kept_when_update_run_started_fails(
    executor: TriggerAgentExecutor, mock_ocean: MagicMock
) -> None:
    mock_ocean.port_client.update_run_started.side_effect = RuntimeError("down")
    run = _workflow_run()

    await executor.execute(run)

    assert run.output == START_OUTPUT


async def _cancel_at(
    executor: TriggerAgentExecutor, run: IntegrationRun, mock: AsyncMock
) -> None:
    """Cancel the execution while it is inside ``mock``, as a shutdown does."""
    reached = asyncio.Event()

    async def hang(*_: Any, **__: Any) -> None:
        reached.set()
        await asyncio.Event().wait()

    mock.side_effect = hang
    worker = asyncio.create_task(executor.execute(run))
    await asyncio.wait_for(reached.wait(), 5)
    worker.cancel()
    with pytest.raises(asyncio.CancelledError):
        await worker


@pytest.mark.parametrize("report_fails", [False, True])
async def test_cancelled_while_starting(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    mock_ocean: MagicMock,
    report_fails: bool,
) -> None:
    if report_fails:
        mock_ocean.port_client.report_run_completed.side_effect = RuntimeError()

    await _cancel_at(executor, _action_run(), client.create_agent_task)

    report = mock_ocean.port_client.report_run_completed
    assert report.await_count == (2 if report_fails else 1)
    kwargs = report.await_args_list[0].kwargs
    assert (kwargs["success"], kwargs["status_label"]) == (False, "Start interrupted")
    assert TASKS_URL in kwargs["message"]


async def test_cancelled_before_the_start_is_left_to_core(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    await _cancel_at(executor, _action_run(), client.get_repository)

    mock_ocean.port_client.report_run_completed.assert_not_awaited()


async def test_cancelled_while_waiting(
    executor: TriggerAgentExecutor, client: MagicMock, mock_ocean: MagicMock
) -> None:
    run = _workflow_run(reportCompletion=True)

    await _cancel_at(executor, run, client.get_agent_task)

    success, label, message = _reported(mock_ocean)
    assert (success, label) == (False, "Wait interrupted")
    assert "still running" in message
    assert LINK in message
    assert run.output == START_OUTPUT


async def test_cancelled_after_the_start_without_waiting(
    executor: TriggerAgentExecutor, mock_ocean: MagicMock
) -> None:
    await _cancel_at(executor, _action_run(), mock_ocean.register_raw)

    assert _reported(mock_ocean)[:2] == (True, "Task started")


@pytest.mark.parametrize(
    "state, expected",
    [("completed", (True, "Task completed")), ("failed", (False, "Task failed"))],
)
async def test_cancelled_after_the_result_is_known(
    executor: TriggerAgentExecutor,
    client: MagicMock,
    mock_ocean: MagicMock,
    state: str,
    expected: tuple[bool, str],
) -> None:
    client.get_agent_task.return_value = _finished_task(state)
    run = _workflow_run(reportCompletion=True)

    await _cancel_at(executor, run, client.find_pull_request_url)

    success, label, message = _reported(mock_ocean)
    assert (success, label) == expected
    assert LINK in message
    assert run.output["state"] == state


def test_metadata_matches_the_spec() -> None:
    spec = json.loads((ROOT / ".port" / "spec.json").read_text())
    (action,) = spec["actions"]

    assert TriggerAgentExecutor.ACTION_NAME == action["name"]
    assert TriggerAgentExecutor.ACTION_ICON == action["icon"]
    assert TriggerAgentExecutor.ACTION_DESCRIPTION == action["description"]
    assert GithubCopilotIntegration.action_executors == [TriggerAgentExecutor]
