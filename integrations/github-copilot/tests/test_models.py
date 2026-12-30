from typing import Any

import pytest
from pydantic import ValidationError

from clients.models import AgentSession, AgentTask


def _task(*sessions: dict[str, Any], **fields: Any) -> AgentTask:
    return AgentTask.model_validate({"id": "t1", "sessions": list(sessions), **fields})


def _session(session_id: str, created_at: str | None = None) -> dict[str, Any]:
    return {"id": session_id, "created_at": created_at}


def _ids(task: AgentTask) -> tuple[str | None, str | None]:
    first, latest = task.first_session, task.latest_session
    return first.id if first else None, latest.id if latest else None


def test_raw_object_is_kept_as_it_was_sent() -> None:
    raw = {
        "id": "t1",
        "archived_at": None,
        "creator": {"id": 1},
        "a_new_field": {"nested": [1]},
        "sessions": [{"id": "s1", "error": None, "usage": {"amount": 5}}],
    }

    task = AgentTask.model_validate(raw)

    assert task.to_raw() == raw
    assert "sessions" not in task.to_raw(exclude={"sessions"})


@pytest.mark.parametrize("raw", [{"message": "accepted"}, {"id": None}, []])
def test_a_task_needs_an_id(raw: Any) -> None:
    with pytest.raises(ValidationError):
        AgentTask.model_validate(raw)


def test_branches_and_pull_request() -> None:
    task = _task(
        artifacts=[
            {"type": "pull", "data": {"id": 5}},
            {
                "type": "branch",
                "data": {"head_ref": "refs/heads/copilot/fix", "base_ref": "main"},
            },
        ]
    )

    assert task.head_branch == "copilot/fix"
    assert task.base_branch == "main"
    assert task.pull_request_id == 5


@pytest.mark.parametrize("artifacts", [None, [], [{"type": "branch", "data": None}]])
def test_no_branches_or_pull_request(artifacts: list[dict[str, Any]] | None) -> None:
    task = _task(artifacts=artifacts)

    assert (task.head_branch, task.base_branch, task.pull_request_id) == (None,) * 3


def test_sessions_are_ordered_by_time_across_precisions() -> None:
    # As text, the whole second sorts after the later fraction of it.
    task = _task(
        _session("fraction", "2026-12-02T19:34:43.540764196Z"),
        _session("whole", "2026-12-02T19:34:43Z"),
    )

    assert _ids(task) == ("whole", "fraction")


def test_sessions_with_unusable_dates_count_as_oldest() -> None:
    task = _task(_session("dated", "2026-12-02"), _session("unreadable", "yesterday"))

    assert _ids(task) == ("unreadable", "dated")
    assert _ids(AgentTask(id="t1")) == (None, None)


@pytest.mark.parametrize(
    "created_at, completed_at, expected",
    [
        ("2026-12-02T19:32:57.540764196Z", "2026-12-02T19:34:43Z", 105.459),
        ("2026-12-02T19:32:57Z", None, None),
        ("not-a-date", "2026-12-02T19:34:43Z", None),
    ],
)
def test_duration_seconds(
    created_at: str, completed_at: str | None, expected: float | None
) -> None:
    session = AgentSession(id="s1", created_at=created_at, completed_at=completed_at)

    assert session.duration_seconds == expected
