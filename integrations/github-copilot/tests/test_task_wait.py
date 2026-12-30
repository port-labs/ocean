from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from actions.abstract_executor import CopilotActionError
from actions.task_wait import TaskResult, get_final_result, wait_for_task
from clients.models import AgentTask

TASK_URL = "https://github.com/my-org/my-repo/tasks/t1"


@pytest.fixture
def sleep() -> Iterator[AsyncMock]:
    with patch("actions.task_wait.asyncio.sleep", AsyncMock()) as mock:
        yield mock


@pytest.fixture
def post_run_log() -> Iterator[AsyncMock]:
    with patch("actions.task_wait.ocean") as mock:
        mock.port_client.post_run_log = AsyncMock()
        yield mock.port_client.post_run_log


def _session(
    state: str,
    created_at: str = "2026-12-02T19:00:00Z",
    error: str | None = None,
) -> dict[str, Any]:
    return {
        "id": "s1",
        "state": state,
        "created_at": created_at,
        "error": {"message": error} if error else None,
    }


def _task(state: str, *sessions: dict[str, Any]) -> AgentTask:
    return AgentTask.model_validate(
        {"id": "t1", "state": state, "sessions": list(sessions)}
    )


def _status_error(
    status: int, headers: dict[str, str] | None = None
) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", "https://api.github.com/agents")
    response = httpx.Response(status, headers=headers, request=request)
    return httpx.HTTPStatusError("error", request=request, response=response)


async def _wait(*results: Any) -> tuple[AgentTask, TaskResult]:
    client = MagicMock()
    client.get_agent_task = AsyncMock(side_effect=list(results))
    return await wait_for_task(client, MagicMock(), "my-org", "my-repo", "t1", TASK_URL)


@pytest.mark.parametrize(
    "state, success, label",
    [
        ("completed", True, "Task completed"),
        ("waiting_for_user", True, "Awaiting input"),
        ("failed", False, "Task failed"),
        ("timed_out", False, "Task expired"),
        ("cancelled", False, "Task cancelled"),
    ],
)
def test_final_states(state: str, success: bool, label: str) -> None:
    # A final state counts even with no session, as a rejected start leaves.
    result = get_final_result(_task(state))

    assert result and (result.success, result.status_label) == (success, label)


@pytest.mark.parametrize(
    "task",
    [
        _task("queued"),
        _task("brand_new_state"),
        _task("idle"),
        _task("idle", _session("completed"), _session("in_progress")),
        _task("idle", _session("queued")),
    ],
)
def test_running_states(task: AgentTask) -> None:
    assert get_final_result(task) is None


@pytest.mark.parametrize(
    "session_state, label",
    [("failed", "Task failed"), ("completed", "Task completed")],
)
@pytest.mark.parametrize("latest_first", [True, False])
def test_idle_takes_the_latest_session(
    session_state: str, label: str, latest_first: bool
) -> None:
    older = _session("cancelled", "2026-12-02T19:00:00Z")
    newer = _session(session_state, "2026-12-02T20:00:00Z")
    sessions = [newer, older] if latest_first else [older, newer]

    result = get_final_result(_task("idle", *sessions))

    assert result and result.status_label == label


def test_failure_gives_githubs_reason() -> None:
    result = get_final_result(_task("failed", _session("failed", error="no quota")))

    assert result == TaskResult(False, "Task failed", "no quota")


async def test_polls_until_the_task_ends_and_logs_state_changes_once(
    sleep: AsyncMock, post_run_log: AsyncMock
) -> None:
    task, result = await _wait(
        _task("queued"), _task("queued"), _task("in_progress"), _task("completed")
    )

    assert (task.state, result.success) == ("completed", True)
    assert [c.args[0] for c in sleep.await_args_list] == [30, 30, 30]
    assert [c.args[1] for c in post_run_log.await_args_list] == [
        f"Copilot task is queued: {TASK_URL}",
        f"Copilot task is in_progress: {TASK_URL}",
    ]


@pytest.mark.parametrize(
    "failure",
    [
        None,
        httpx.ReadTimeout("slow"),
        _status_error(502),
        _status_error(429),
        _status_error(403, {"retry-after": "7"}),
        ValueError("bad body"),
    ],
)
async def test_temporary_failures_are_tolerated(
    sleep: AsyncMock, failure: Exception | None
) -> None:
    _, result = await _wait(failure, _task("completed"))

    assert result.success
    sleep.assert_awaited_once_with(30)


@pytest.mark.parametrize("status", [401, 403])
async def test_refused_token_fails_at_once(sleep: AsyncMock, status: int) -> None:
    with pytest.raises(CopilotActionError, match=TASK_URL) as error:
        await _wait(_status_error(status))

    assert error.value.status_label == "Access lost"
    sleep.assert_not_awaited()


async def test_times_out_after_ten_minutes(
    sleep: AsyncMock, post_run_log: AsyncMock
) -> None:
    with pytest.raises(CopilotActionError, match=TASK_URL) as error:
        await _wait(*[_task("in_progress")] * 21)

    assert error.value.status_label == "Timed out"
    assert sum(c.args[0] for c in sleep.await_args_list) == 600
