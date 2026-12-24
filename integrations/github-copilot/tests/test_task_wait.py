from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from actions.exceptions import CopilotActionError
from actions.task_wait import (
    TaskOutcome,
    first_session,
    latest_session,
    wait_for_task,
)

TASK_URL = "https://github.com/my-org/my-repo/tasks/t1"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def clock() -> Generator[FakeClock, None, None]:
    fake = FakeClock()
    with (
        patch("actions.task_wait.time.monotonic", fake.monotonic),
        patch("actions.task_wait.asyncio.sleep", fake.sleep),
    ):
        yield fake


def _session(
    state: str,
    created_at: str = "2026-12-02T19:00:00Z",
    error: str | None = None,
) -> dict[str, Any]:
    return {
        "state": state,
        "created_at": created_at,
        "error": {"message": error} if error else None,
    }


def _task(state: str, *sessions: dict[str, Any]) -> dict[str, Any]:
    return {"id": "t1", "state": state, "sessions": list(sessions)}


def _status_error(
    status: int, headers: dict[str, str] | None = None
) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", "https://api.github.com/agents")
    response = httpx.Response(status, headers=headers, request=request)
    return httpx.HTTPStatusError("error", request=request, response=response)


async def _wait(
    *results: Any, timeout: float = 600
) -> tuple[TaskOutcome, AsyncMock, AsyncMock]:
    fetch = AsyncMock(side_effect=list(results))
    on_state_change = AsyncMock()
    outcome = await wait_for_task(fetch, timeout, on_state_change, TASK_URL)
    return outcome, fetch, on_state_change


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
async def test_final_states(
    clock: FakeClock, state: str, success: bool, label: str
) -> None:
    # A final state ends the wait even with no session, as a rejected start leaves.
    outcome, _, on_state_change = await _wait(_task(state))

    assert outcome == TaskOutcome(success, label, _task(state))
    assert clock.sleeps == []
    on_state_change.assert_not_awaited()


async def test_non_final_states_keep_polling_and_report_changes_once(
    clock: FakeClock,
) -> None:
    outcome, _, on_state_change = await _wait(
        _task("queued"),
        _task("queued"),
        _task("in_progress"),
        _task("brand_new_state"),
        _task("completed"),
    )

    assert outcome.status_label == "Task completed"
    assert clock.sleeps == [30, 30, 30, 30]
    assert [c.args[0] for c in on_state_change.await_args_list] == [
        "queued",
        "in_progress",
        "brand_new_state",
    ]


@pytest.mark.parametrize(
    "task",
    [
        _task("idle"),
        _task("idle", _session("completed"), _session("in_progress")),
        _task("idle", _session("queued")),
    ],
)
async def test_idle_with_no_ended_session_keeps_polling(
    clock: FakeClock, task: dict[str, Any]
) -> None:
    outcome, fetch, _ = await _wait(task, _task("completed"))

    assert outcome.status_label == "Task completed"
    assert fetch.await_count == 2


@pytest.mark.parametrize(
    "session_state, label",
    [
        ("failed", "Task failed"),
        ("timed_out", "Task expired"),
        ("cancelled", "Task cancelled"),
        ("waiting_for_user", "Awaiting input"),
        ("completed", "Task completed"),
        ("idle", "Task completed"),
    ],
)
@pytest.mark.parametrize("latest_first", [True, False])
async def test_idle_takes_the_latest_session(
    clock: FakeClock, session_state: str, label: str, latest_first: bool
) -> None:
    older = _session("completed", "2026-12-02T19:00:00Z")
    newer = _session(session_state, "2026-12-02T20:00:00Z")
    sessions = [newer, older] if latest_first else [older, newer]

    outcome, _, _ = await _wait(_task("idle", *sessions))

    assert outcome.status_label == label


@pytest.mark.parametrize(
    "failure",
    [
        None,
        httpx.ConnectError("down"),
        httpx.ReadTimeout("slow"),
        _status_error(502),
        ValueError("bad body"),
    ],
)
async def test_temporary_failures_are_tolerated(
    clock: FakeClock, failure: Exception | None
) -> None:
    outcome, _, _ = await _wait(failure, _task("completed"))

    assert outcome.success
    assert clock.sleeps == [30]


async def test_rate_limit_waits_grow_until_a_poll_gets_through(
    clock: FakeClock,
) -> None:
    await _wait(
        _status_error(429),
        _status_error(429),
        _task("queued"),
        _status_error(429),
        _status_error(403, {"retry-after": "7"}),
        _task("completed"),
    )

    assert clock.sleeps == [60, 120, 30, 60, 7]


async def test_rate_limit_wait_is_capped_at_the_deadline(clock: FakeClock) -> None:
    outcome, fetch, _ = await _wait(
        _status_error(403, {"retry-after": "3600"}),
        _status_error(429),
        timeout=100,
    )

    assert outcome.status_label == "Timed out"
    assert clock.sleeps == [100]
    assert fetch.await_count == 2


@pytest.mark.parametrize(
    "status, refused", [(401, "the token (401)"), (403, "access (403)")]
)
async def test_refused_token_fails_at_once(
    clock: FakeClock, status: int, refused: str
) -> None:
    with pytest.raises(CopilotActionError) as error:
        await _wait(_status_error(status))

    assert refused in str(error.value)
    assert "may still be running" in str(error.value)
    assert TASK_URL in str(error.value)
    assert error.value.status_label == "Access lost"
    assert clock.sleeps == []


async def test_deadline_polls_one_last_time(clock: FakeClock) -> None:
    running = _task("in_progress")

    outcome, fetch, _ = await _wait(running, running, running, timeout=45)

    assert outcome == TaskOutcome(False, "Timed out", running)
    assert clock.sleeps == [30, 15]
    assert fetch.await_count == 3


async def test_task_ending_just_before_the_deadline_is_not_timed_out(
    clock: FakeClock,
) -> None:
    outcome, _, _ = await _wait(_task("in_progress"), _task("completed"), timeout=10)

    assert outcome.status_label == "Task completed"


async def test_deadline_without_any_task_read(clock: FakeClock) -> None:
    outcome, _, _ = await _wait(None, None, timeout=10)

    assert outcome == TaskOutcome(False, "Timed out", None)


def test_completed_message_links_the_pull_request_or_names_the_branch() -> None:
    outcome = TaskOutcome(True, "Task completed", _task("completed"))

    with_pr = outcome.message(TASK_URL, "https://github.com/pr/1", "copilot/x")
    assert "https://github.com/pr/1" in with_pr
    assert "draft" in with_pr
    assert "copilot/x" not in with_pr

    with_branch = outcome.message(TASK_URL, head_branch="copilot/x")
    assert "Any changes are on branch copilot/x" in with_branch

    assert outcome.message(TASK_URL) == f"Copilot finished the task.\nTask: {TASK_URL}"


@pytest.mark.parametrize(
    "label, task, expected",
    [
        ("Awaiting input", _task("waiting_for_user"), "waiting for input"),
        (
            "Task failed",
            _task(
                "failed",
                _session("failed", "2026-12-02T20:00:00Z", "newest error"),
                _session("failed", "2026-12-02T19:00:00Z", "old error"),
            ),
            "newest error",
        ),
        ("Task failed", _task("failed"), "GitHub gave no reason"),
        (
            "Task expired",
            _task("timed_out", _session("timed_out", error="ran too long")),
            "ran too long",
        ),
        (
            "Task expired",
            _task("timed_out", _session("timed_out")),
            "GitHub gave no reason",
        ),
        ("Task cancelled", _task("cancelled"), "cancelled"),
        ("Timed out", None, "timeoutSeconds (max 6000)"),
    ],
)
def test_messages(label: str, task: dict[str, Any] | None, expected: str) -> None:
    message = TaskOutcome(False, label, task).message(TASK_URL)

    assert expected in message
    assert TASK_URL in message


def test_sessions_are_ordered_by_time_across_precisions() -> None:
    # As text, the whole second sorts after the later fraction of it.
    whole = _session("completed", "2026-12-02T19:34:43Z")
    fraction = _session("completed", "2026-12-02T19:34:43.540764196Z")
    task = _task("completed", fraction, whole)

    assert first_session(task) is whole
    assert latest_session(task) is fraction


def test_sessions_with_unusable_dates_do_not_raise() -> None:
    dated = _session("completed")
    undated: list[dict[str, Any]] = [
        {"state": "completed"},
        {"created_at": None},
        {"created_at": "yesterday"},
    ]
    task = _task("completed", undated[0], dated, *undated[1:])

    assert first_session(task) is dated
    assert latest_session(task) is dated
    assert latest_session(_task("completed", *undated)) is undated[-1]
    assert first_session({"id": "t1"}) is None
